"""Ροή εργασίας για το web UI (ό,τι έκανε πριν το Streamlit interface).

1. load_dataset   παραγωγή μιας περιοχής από τη βάση SQLite (κατεβαίνει ό,τι λείπει) ή από CSV
                  και την κρατά στη μνήμη για τα επόμενα βήματα
2. run_detection  βρίσκει τις πτώσεις, προαιρετικά με ανάλυση καιρού, φτιάχνει πίνακα + σύνοψη
                  και αποθηκεύει την εκτέλεση στη βάση (πίνακες runs, drops)
3. day_detail     δεδομένα για την «Ανάλυση ημέρας» μίας πτώσης (γράφημα, χάρτες, δορυφόρος)
4. satellite_png  δορυφορική εικόνα για μία στιγμή

Όλες οι συναρτήσεις επιστρέφουν απλά dict· το api.py τα μετατρέπει σε JSON με to_json().
"""
from __future__ import annotations

import base64
import os
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np
import pandas as pd

from . import db
from .classify import analyse, regression, spatial_stats
from .detect import Drop, drops_table, find_drops
from .regions import GROUPS, NEEDS_KEY, REGIONS, SOURCE_INFO, Region, expand_bbox
from .sources import PV_COL, default_pv_columns, parse_user_csv, read_any_csv, resolution_min
from .tsoc import page_url
from .weather import SATELLITES, fetch_image, image_is_blank, image_url, satellite_for, satellite_time

WEATHER_SOURCES = [
    "Ακτινοβολία: Open-Meteo Satellite Radiation API (EUMETSAT MTG/MSG, JMA Himawari, NOAA GOES)",
    "Νέφωση: Open-Meteo Historical (ERA5, ωριαία)",
    "Σκόνη: Open-Meteo Air Quality (CAMS, ωριαία)",
]


class UserError(ValueError):
    """Λάθος στα στοιχεία του χρήστη (HTTP 400)."""


class NotFound(LookupError):
    """Δεν υπάρχει πια το σύνολο δεδομένων (π.χ. επανεκκίνηση server) → HTTP 404."""


# ---------------------------------------------------------------- βοηθητικά
def to_json(o):
    """Μετατρέπει pandas/numpy τιμές σε τιμές που δέχεται το JSON (NaN → null)."""
    if isinstance(o, dict):
        return {str(k): to_json(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_json(v) for v in o]
    if o is None or o is pd.NaT:
        return None
    if isinstance(o, pd.Timestamp):
        return o.isoformat()
    if isinstance(o, date):
        return o.isoformat()
    if isinstance(o, (bool, np.bool_)):
        return bool(o)
    if isinstance(o, (int, np.integer)):
        return int(o)
    if isinstance(o, (float, np.floating)):
        return float(o) if np.isfinite(o) else None
    return o


def _wall(t: pd.Timestamp) -> str:
    """Ώρα «τοίχου» χωρίς ζώνη (για το Plotly, που δεν καταλαβαίνει offsets)."""
    return t.strftime("%Y-%m-%d %H:%M:%S")


def _region(key: str) -> Region:
    try:
        return REGIONS[key]
    except KeyError:
        raise UserError(f"Άγνωστη περιοχή: {key}") from None


def _parse_date(s: str) -> date:
    try:
        return date.fromisoformat(str(s))
    except ValueError:
        raise UserError(f"Μη έγκυρη ημερομηνία: {s}") from None


# ---------------------------------------------------------------- κατάλογος περιοχών
def catalog() -> dict:
    regions = []
    for r in REGIONS.values():
        if r.source == "csv":   # χωρίς δημόσια πηγή δεδομένων: δεν εμφανίζονται στο UI
            continue
        sat = satellite_for(r.center[1])
        item = {"key": r.key, "name": r.name, "en": r.en, "code": r.code, "group": r.group, "source": r.source,
                "timezone": r.timezone, "note": r.note, "source_info": SOURCE_INFO[r.source],
                "satellite": SATELLITES[sat][0]}
        if r.source in NEEDS_KEY:
            env, link = NEEDS_KEY[r.source]
            item["key_env"], item["key_link"] = env, link
            item["key_from_env"] = bool(os.environ.get(env))
        regions.append(item)
    return {"groups": GROUPS, "regions": regions, "weather_sources": WEATHER_SOURCES,
            "max_date": (date.today() - timedelta(days=1)).isoformat()}


def csv_preview(content_b64: str) -> dict:
    try:
        df = read_any_csv(base64.b64decode(content_b64))
    except Exception as e:
        raise UserError(f"Δεν διαβάστηκε το CSV: {e}") from None
    return {"columns": [str(c) for c in df.columns],
            "rows": df.head(5).astype(object).where(df.head(5).notna(), None).values.tolist()}


# ---------------------------------------------------------------- σύνολα δεδομένων στη μνήμη
@dataclass
class Dataset:
    id: str
    region: Region
    start: date
    end: date
    gen: pd.DataFrame
    result: dict = field(default_factory=dict)   # τελευταία ανάλυση: pv, drops, analyses


_DATASETS: OrderedDict[str, Dataset] = OrderedDict()
_LOCK = threading.Lock()
_MAX_DATASETS = 20


def _remember(store: OrderedDict, key, value, limit: int):
    with _LOCK:
        store[key] = value
        store.move_to_end(key)
        while len(store) > limit:
            store.popitem(last=False)


def _dataset(dataset_id: str) -> Dataset:
    ds = _DATASETS.get(dataset_id)
    if ds is None:
        raise NotFound("Τα δεδομένα δεν υπάρχουν πια στον server. Πάτα ξανά «Βρες drops».")
    return ds


def load_dataset(region_key: str, start: str, end: str, api_key: str = "", csv: dict | None = None) -> dict:
    region = _region(region_key)
    d0, d1 = _parse_date(start), _parse_date(end)
    if d1 < d0:
        raise UserError("Η ημερομηνία τέλους είναι πριν την αρχή.")

    warnings: list[str] = []
    if region.source == "csv":
        if not csv or not csv.get("content_b64") or not csv.get("pv_cols") or not csv.get("time_col"):
            raise UserError("Ανέβασε CSV (στήλη χρόνου + στήλη MW ή kW) και διάλεξε τις στήλες.")
        try:
            s = parse_user_csv(base64.b64decode(csv["content_b64"]), csv["time_col"], list(csv["pv_cols"]),
                               region.timezone, bool(csv.get("in_utc")),
                               0.001 if csv.get("unit") == "kW" else 1.0)
        except Exception as e:
            raise UserError(f"Δεν διαβάστηκε το CSV: {e}") from None
        gen = s.rename(PV_COL).to_frame()
        lo, hi = pd.Timestamp(d0, tz=region.timezone), pd.Timestamp(d1 + timedelta(days=1), tz=region.timezone)
        gen = gen[(gen.index >= lo) & (gen.index < hi)]
    else:
        if not api_key and region.source in NEEDS_KEY:
            api_key = os.environ.get(NEEDS_KEY[region.source][0], "")
        # Από τη βάση· κατεβαίνουν μόνο οι μέρες που λείπουν ή δεν είναι ακόμα οριστικές.
        gen, problems = db.get_generation(region, d0, d1, api_key=api_key)
        if problems:
            if gen.empty:
                msg = f"Δεν κατέβηκαν δεδομένα ({SOURCE_INFO[region.source]}): {'; '.join(problems)}"
                if region.source == "tsoc":
                    msg += f" — Δοκίμασε να ανοίξεις τη σελίδα: {page_url(d0)}"
                raise RuntimeError(msg)
            warnings += [f"Δεν ανανεώθηκαν οι μέρες {p} (χρησιμοποιούνται όσα υπάρχουν στη βάση)."
                         for p in problems]

    if gen.empty:
        raise UserError("Η πηγή δεν επέστρεψε δεδομένα για αυτές τις ημερομηνίες.")

    ds = Dataset(uuid.uuid4().hex, region, d0, d1, gen)
    _remember(_DATASETS, ds.id, ds, _MAX_DATASETS)
    head = gen.head(8)
    return {
        "dataset_id": ds.id,
        "columns": [str(c) for c in gen.columns],
        "default_pv_cols": default_pv_columns(gen),
        "preview": {"columns": ["Χρόνος", *map(str, gen.columns)],
                    "rows": [[_wall(t), *row] for t, row in zip(head.index, head.to_numpy().tolist())]},
        "n_rows": len(gen),
        "source_info": SOURCE_INFO[region.source],
        "is_tsoc": region.source == "tsoc",
        "timezone": region.timezone,
        "warnings": warnings,
    }


# ---------------------------------------------------------------- καιρός ανά μέρα
def load_weather(region_key: str, day: str) -> dict:
    """Δορυφόρος, ERA5 και σκόνη για μία μέρα, από τη βάση (κατεβαίνουν μόνο όσα λείπουν)."""
    return db.get_weather(REGIONS[region_key], pd.Timestamp(day).date())


# ---------------------------------------------------------------- εύρεση drops
def run_detection(dataset_id: str, pv_cols: list[str], threshold: float = 30, method: str = "normalized",
                  max_window: float = 2.0, min_elev: float = 15, top_n: int = 10,
                  weather: bool = True) -> dict:
    ds = _dataset(dataset_id)
    region, gen = ds.region, ds.gen
    pv_cols = [c for c in pv_cols if c in gen.columns]
    if not pv_cols:
        raise UserError("Διάλεξε τη στήλη των φωτοβολταϊκών.")
    if method not in ("normalized", "raw"):
        raise UserError("Η μέθοδος πρέπει να είναι normalized ή raw.")

    pv = gen[pv_cols].sum(axis=1, min_count=1).rename("PV")
    res_min = resolution_min(pv)
    lat, lon = region.center
    min_mw = max(0.5, 0.05 * float(pv.max())) if pv.notna().any() else 1.0
    drops = find_drops(pv, lat, lon, threshold_pct=float(threshold), method=method,
                       max_window_h=float(max_window), min_sun_elev=float(min_elev), min_mw=min_mw)
    key_metric = "drop_pct_norm" if method == "normalized" else "drop_pct_raw"
    drops = sorted(drops, key=lambda d: getattr(d, key_metric), reverse=True)[: int(top_n)]
    drops = sorted(drops, key=lambda d: d.start_local)

    analyses: list[dict] = [{} for _ in drops]
    weather_errors: dict[str, dict] = {}
    if weather and drops:
        for day in sorted({d.day for d in drops}):
            w = load_weather(region.key, day)
            if w["errors"]:
                weather_errors[day] = w["errors"]
        for n, d in enumerate(drops):
            w = load_weather(region.key, d.day)
            analyses[n] = analyse(d, w["sat"], w["era5"], w["dust"])

    run_id = db.save_run(
        region, ds.start, ds.end,
        {"pv_cols": pv_cols, "threshold": threshold, "method": method, "max_window": max_window,
         "min_elev": min_elev, "top_n": top_n, "weather": weather},
        {"min_mw": min_mw, "resolution_min": res_min}, drops, analyses)
    ds.result = {"pv": pv, "drops": drops, "analyses": analyses, "key_metric": key_metric, "run_id": run_id}

    table = drops_table(drops)
    if weather and drops:
        table["Αιτία"] = [a.get("cause", "") for a in analyses]
        table["Τύπος"] = [a.get("cause_detail", "") for a in analyses]
        table["Πτώση ακτινοβολίας δορυφόρου (%)"] = [a.get("irr_drop_pct") for a in analyses]
        table["Σημεία με σύννεφο"] = [a.get("cloudy_frac") for a in analyses]
        table["Νέφωση ERA5 (%)"] = [a.get("era5_cc") for a in analyses]
        table["Σκόνη max (μg/m³)"] = [a.get("dust_max") for a in analyses]
        table["AOD max"] = [a.get("aod_max") for a in analyses]

    return {
        "region": {"key": region.key, "name": region.name, "timezone": region.timezone},
        "start": ds.start, "end": ds.end, "run_id": run_id,
        "threshold": threshold, "method": method, "weather": bool(weather),
        "resolution_min": res_min, "pv_max": float(pv.max()) if pv.notna().any() else None,
        "min_mw": min_mw, "hourly_warning": bool(res_min >= 60) if np.isfinite(res_min) else False,
        "drops": [{
            "index": n,
            "label": (f"{d.start_local:%d/%m/%Y}  {d.start_local:%H:%M}–{d.min_local:%H:%M}  "
                      f"({getattr(d, key_metric):.0f}%)"),
            "day": d.day,
            "cause": analyses[n].get("cause"),
        } for n, d in enumerate(drops)],
        "table": {"columns": list(table.columns), "rows": table.to_numpy().tolist()} if len(table) else
                 {"columns": [], "rows": []},
        "summary": _summary(table) if weather and drops else None,
        "weather_errors": weather_errors,
    }


def _summary(table: pd.DataFrame) -> dict:
    x = pd.to_numeric(table["Πτώση ακτινοβολίας δορυφόρου (%)"], errors="coerce").to_numpy(dtype=float)
    y = pd.to_numeric(table["% (διορθ. για τον ήλιο)"], errors="coerce").to_numpy(dtype=float)
    counts = table["Αιτία"].value_counts()
    return {
        "points": [{"x": xi, "y": yi, "cause": c, "label": f"{dd} {tt}"}
                   for xi, yi, c, dd, tt in zip(x, y, table["Αιτία"], table["Ημερομηνία"], table["Από (τοπική ώρα)"])],
        "regression": regression(x, y),
        "counts": [{"cause": k, "n": int(v)} for k, v in counts.items()],
    }


# ---------------------------------------------------------------- ανάλυση μίας πτώσης
def day_detail(dataset_id: str, index: int) -> dict:
    ds = _dataset(dataset_id)
    if not ds.result:
        raise UserError("Δεν έχει γίνει ακόμα εύρεση drops.")
    region = ds.region
    drops: list[Drop] = ds.result["drops"]
    if not 0 <= index < len(drops):
        raise UserError("Μη έγκυρη πτώση.")
    d = drops[index]
    a = ds.result["analyses"][index]
    w = load_weather(region.key, d.day)
    if not a:
        a = analyse(d, w["sat"], w["era5"], w["dust"])
        ds.result["analyses"][index] = a
        db.update_drop_analysis(ds.result["run_id"], index, a)
    tz = region.timezone

    pv: pd.Series = ds.result["pv"]
    day_pv = pv[pv.index.date == pd.Timestamp(d.day).date()]
    out: dict = {
        "drop": {
            "day": d.day, "mw_start": d.mw_start, "mw_min": d.mw_min, "drop_mw": d.drop_mw,
            "drop_pct_raw": d.drop_pct_raw, "drop_pct_norm": d.drop_pct_norm,
            "minutes_to_min": d.minutes_to_min, "ramp_mw_per_min": d.ramp_mw_per_min,
            "duration_min": d.duration_min,
            "start_local": _wall(d.start_local), "min_local": _wall(d.min_local),
            "recovery_local": _wall(d.recovery_local) if d.recovery_local is not None else None,
            "caption": (f"Τοπική ώρα {d.start_local:%H:%M}–{d.min_local:%H:%M} ({tz}, "
                        f"UTC{d.start_local:%z}) = UTC {d.start_utc:%H:%M}–{d.min_utc:%H:%M}. "
                        "Ο δορυφόρος και τα καιρικά δεδομένα είναι σε UTC· εδώ όλα έχουν ευθυγραμμιστεί."),
            "date_label": f"{d.start_local:%d/%m/%Y}",
        },
        "analysis": a,
        "pv": {"t": [_wall(t) for t in day_pv.index], "mw": day_pv.to_numpy().tolist()},
        "spatial": None, "maps": [], "weather_errors": w.get("errors", {}),
        "named_points": bool(region.named_points),
    }

    st_df = spatial_stats(w["sat"]) if w["sat"] is not None else pd.DataFrame()
    if not st_df.empty:
        t_local = st_df["time"].dt.tz_convert(tz)
        out["spatial"] = {"t": [_wall(t) for t in t_local], "k_mean": st_df["k_mean"].tolist(),
                          "clear_frac": (1 - st_df["cloudy_frac"]).tolist()}

    # Χάρτης σημείων: πού είχε σύννεφο λίγο πριν και τη στιγμή του ελάχιστου
    sat = w["sat"]
    if sat is not None and not sat.empty and "sat_time_min_utc" in a:
        snap = sat[sat["time"] == a["sat_time_min_utc"]]
        before = sat[sat["time"] <= d.start_utc + pd.Timedelta(minutes=5)]
        before = before[before["time"] == before["time"].max()] if not before.empty else before
        for frame, title in ((before, "Λίγο πριν την πτώση"), (snap, "Στο ελάχιστο")):
            if frame.empty:
                continue
            k_by_pt = dict(zip(frame["point"], frame["k"]))
            t = frame["time"].iloc[0]
            out["maps"].append({
                "title": f"{title}: {t.tz_convert(tz):%H:%M} τοπική / {t:%H:%M} UTC",
                "points": [{"name": n, "lat": la, "lon": lo, "k": k_by_pt.get(n)}
                           for n, (la, lo) in region.points.items() if n in k_by_pt],
            })

    # Δορυφορικές εικόνες της ίδιας στιγμής
    sat_key = satellite_for(region.center[1])
    sat_name, layers, step, archive = SATELLITES[sat_key]
    bbox = expand_bbox(region.bbox)
    moments = [("Αρχή πτώσης", d.start_utc), ("Ελάχιστο", d.min_utc)]
    if d.recovery_local is not None:
        moments.append(("Ανάκαμψη", d.recovery_local.tz_convert("UTC")))
    out["satellite"] = {
        "key": sat_key, "name": sat_name, "step": step, "archive": archive,
        "layers": [{"id": l, "label": lab} for l, lab in layers],
        "moments": [{
            "title": title, "t_utc": t.isoformat(),
            "caption": (f"{title}: {satellite_time(t, step).tz_convert(tz):%H:%M} τοπική = "
                        f"{satellite_time(t, step):%H:%M} UTC"),
            "scan_utc": f"{satellite_time(t, step):%d/%m/%Y %H:%M}",
            "urls": {l: image_url(sat_key, l, t, bbox) for l, _ in layers},
        } for title, t in moments],
    }
    return out


def satellite_png(region_key: str, layer: str, t_utc: str) -> bytes | None:
    """Δορυφορική εικόνα (PNG) ή None αν δεν υπάρχει για αυτή τη στιγμή."""
    region = _region(region_key)
    sat_key = satellite_for(region.center[1])
    if layer not in {l for l, _ in SATELLITES[sat_key][1]}:
        raise UserError(f"Άγνωστος τύπος εικόνας: {layer}")
    try:
        t = pd.Timestamp(t_utc)
    except ValueError:
        raise UserError(f"Μη έγκυρος χρόνος: {t_utc}") from None
    t = t.tz_localize("UTC") if t.tz is None else t.tz_convert("UTC")
    img = fetch_image(image_url(sat_key, layer, t, expand_bbox(region.bbox)))
    if not img or image_is_blank(img):
        return None
    return img
