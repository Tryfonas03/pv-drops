"""Σύγκριση κάθε drop με τον καιρό της ίδιας ώρας και εκτίμηση αιτίας.

Μετρικές (όλες για το παράθυρο του drop, σε UTC):
  k_before        δείκτης καθαρού ουρανού (μέσος όρος σημείων) λίγο πριν την πτώση
  k_min           ο χαμηλότερος μέσος k μέσα στο παράθυρο
  irr_drop_pct    πτώση της ακτινοβολίας από δορυφόρο (διορθωμένη για τον ήλιο), %
  cloudy_frac     ποσοστό σημείων του νησιού με k < 0.6 τη στιγμή του ελάχιστου
  k_spread        τυπική απόκλιση του k μεταξύ σημείων (μεγάλη → διάσπαρτα σύννεφα)
  era5_cc         μέση συνολική νέφωση ERA5 (%) την ώρα του ελάχιστου
  dust_max / aod_max  σκόνη (μg/m³) και AOD την ημέρα

Κανόνες αιτίας (απλοί και διαφανείς, ώστε να τους εξηγήσεις στην πτυχιακή):
  Σύννεφα  : irr_drop_pct ≥ 15 ή cloudy_frac ≥ 0.25 ή era5_cc ≥ 50
             → «καθολική νέφωση (overcast)» αν cloudy_frac ≥ 0.75 και k_spread < 0.15,
               αλλιώς «διάσπαρτα σύννεφα»
  Σκόνη    : dust_max ≥ 100 μg/m³ ή aod_max ≥ 0.6
  Άλλο     : καμία καιρική ένδειξη → πιθανή εντολή περικοπής, απώλεια σήματος, βλάβη
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .detect import Drop

CLOUDY_K = 0.6
THRESH = {"irr_drop_pct": 15.0, "cloudy_frac": 0.25, "era5_cc": 50.0,
          "overcast_frac": 0.75, "overcast_spread": 0.15, "dust": 100.0, "aod": 0.6}


def _window(df: pd.DataFrame, t0: pd.Timestamp, t1: pd.Timestamp) -> pd.DataFrame:
    return df[(df["time"] >= t0) & (df["time"] <= t1)]


def spatial_stats(sat: pd.DataFrame) -> pd.DataFrame:
    """Ανά χρονική στιγμή: μέσος k, ποσοστό σημείων με σύννεφο, διασπορά k, μέση GHI."""
    if sat is None or sat.empty:
        return pd.DataFrame()
    g = sat.dropna(subset=["k"]).groupby("time")
    return pd.DataFrame({
        "k_mean": g["k"].mean(),
        "k_spread": g["k"].std(),
        "cloudy_frac": g["k"].apply(lambda s: float((s < CLOUDY_K).mean())),
        "ghi_mean": g["ghi"].mean(),
        "ghi_clear_mean": g["ghi_clear"].mean(),
        "n_points": g["k"].count(),
    }).reset_index()


def analyse(drop: Drop, sat: pd.DataFrame | None, era5: pd.DataFrame | None,
            dust_df: pd.DataFrame | None) -> dict:
    t0 = drop.start_utc
    t_end = (drop.recovery_local.tz_convert("UTC") if drop.recovery_local is not None
             else drop.min_utc + pd.Timedelta(minutes=30))
    res: dict = {}

    stats = spatial_stats(sat) if sat is not None else pd.DataFrame()
    if not stats.empty:
        before = stats[(stats["time"] >= t0 - pd.Timedelta(minutes=30)) & (stats["time"] <= t0 + pd.Timedelta(minutes=5))]
        during = stats[(stats["time"] >= t0) & (stats["time"] <= max(t_end, drop.min_utc + pd.Timedelta(minutes=15)))]
        if not before.empty and not during.empty:
            k_before = float(before["k_mean"].max())
            row_min = during.loc[during["k_mean"].idxmin()]
            res.update({
                "k_before": round(k_before, 3),
                "k_min": round(float(row_min["k_mean"]), 3),
                "irr_drop_pct": round((k_before - float(row_min["k_mean"])) / k_before * 100, 1) if k_before > 0 else np.nan,
                "cloudy_frac": round(float(row_min["cloudy_frac"]), 2),
                "k_spread": round(float(row_min["k_spread"]), 3) if pd.notna(row_min["k_spread"]) else np.nan,
                "sat_time_min_utc": row_min["time"],
            })

    if era5 is not None and not era5.empty:
        h = drop.min_utc.floor("h")
        e = _window(era5, h - pd.Timedelta(hours=1), h + pd.Timedelta(hours=1))
        if not e.empty:
            at = e[e["time"] == e.iloc[(e["time"] - h).abs().argsort()[:1]]["time"].iloc[0]]
            res.update({
                "era5_cc": round(float(at["cloud_cover"].mean()), 0),
                "era5_low": round(float(at["cloud_cover_low"].mean()), 0),
                "era5_mid": round(float(at["cloud_cover_mid"].mean()), 0),
                "era5_high": round(float(at["cloud_cover_high"].mean()), 0),
                "era5_overcast_frac": round(float((at["cloud_cover"] >= 80).mean()), 2),
            })

    if dust_df is not None and not dust_df.empty:
        d = _window(dust_df, t0 - pd.Timedelta(hours=3), t_end + pd.Timedelta(hours=3))
        if not d.empty:
            res["dust_max"] = round(float(d["dust"].max()), 0)
            res["aod_max"] = round(float(d["aerosol_optical_depth"].max()), 2)

    res.update(_cause(res, drop))
    return res


def _cause(m: dict, drop: Drop) -> dict:
    T = THRESH
    have_sat = "irr_drop_pct" in m
    cloud = ((have_sat and (m["irr_drop_pct"] >= T["irr_drop_pct"] or m["cloudy_frac"] >= T["cloudy_frac"]))
             or m.get("era5_cc", 0) >= T["era5_cc"])
    dusty = m.get("dust_max", 0) >= T["dust"] or m.get("aod_max", 0) >= T["aod"]

    if cloud:
        overcast = (have_sat and m["cloudy_frac"] >= T["overcast_frac"]
                    and (pd.isna(m.get("k_spread")) or m["k_spread"] < T["overcast_spread"])) \
                   or (not have_sat and m.get("era5_overcast_frac", 0) >= 0.75)
        kind = "καθολική νέφωση (overcast)" if overcast else "διάσπαρτα σύννεφα"
        cause = "Σύννεφα + σκόνη" if dusty else "Σύννεφα"
        detail = kind
    elif dusty:
        cause, detail = "Σκόνη", "αυξημένη σκόνη χωρίς σημαντική νέφωση"
    elif not have_sat and "era5_cc" not in m:
        cause, detail = "Άγνωστο", "δεν βρέθηκαν καιρικά δεδομένα"
    else:
        cause = "Άλλο (όχι καιρός)"
        detail = "καθαρός ουρανός: πιθανή εντολή περικοπής του διαχειριστή, απώλεια σήματος/μέτρησης ή βλάβη"

    # Πόσο «ακολουθεί» η παραγωγή την ακτινοβολία: ≈1 σημαίνει ότι η πτώση εξηγείται από τον ήλιο.
    ratio = (drop.drop_pct_norm / m["irr_drop_pct"]) if have_sat and m["irr_drop_pct"] > 1 else np.nan
    return {"cause": cause, "cause_detail": detail, "pv_vs_irr_ratio": round(float(ratio), 2) if pd.notna(ratio) else np.nan}


def regression(x: np.ndarray, y: np.ndarray) -> dict | None:
    """Ευθεία y = a·x + b με ελάχιστα τετράγωνα και R² (για τη μαθηματική σχέση στην πτυχιακή)."""
    x, y = np.asarray(x, float), np.asarray(y, float)
    ok = np.isfinite(x) & np.isfinite(y)
    if ok.sum() < 3:
        return None
    a, b = np.polyfit(x[ok], y[ok], 1)
    pred = a * x[ok] + b
    ss_res = float(((y[ok] - pred) ** 2).sum())
    ss_tot = float(((y[ok] - y[ok].mean()) ** 2).sum())
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else np.nan
    return {"a": float(a), "b": float(b), "r2": float(r2), "n": int(ok.sum())}
