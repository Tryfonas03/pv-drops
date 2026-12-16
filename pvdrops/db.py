"""Βάση SQLite (data/pvdrops.sqlite): παραγωγή, καιρός και αποτελέσματα.

Πίνακες
  regions         περιοχές (από regions.py, ενημερώνεται σε κάθε εκκίνηση)
  weather_points  σημεία κάθε περιοχής όπου ζητάμε ακτινοβολία / νέφωση / σκόνη
  generation      παραγωγή ανά σειρά (π.χ. "Φωτοβολταϊκά (MW)", "Ζήτηση (MW)"), MW
  gen_columns     σειρά εμφάνισης των σειρών κάθε περιοχής
  irradiance      ακτινοβολία δορυφόρου ανά σημείο: ghi, ghi_clear, k
  clouds          νέφωση ERA5 ανά σημείο (%)
  dust            σκόνη CAMS ανά σημείο (μg/m³) και AOD
  fetch_log       ποιες μέρες έχουν κατέβει, για κάθε είδος (pv, sat, era5, dust) και περιοχή
  runs            κάθε εκτέλεση «Βρες drops» με τις ρυθμίσεις της
  drops           οι πτώσεις κάθε εκτέλεσης, με την ανάλυση καιρού και την αιτία
Όψεις
  v_drops         drops + ρυθμίσεις εκτέλεσης + όνομα περιοχής
  v_generation    παραγωγή με όνομα περιοχής

Όλοι οι χρόνοι *_utc είναι κείμενο "YYYY-MM-DD HH:MM:SS" σε UTC (λειτουργούν οι συναρτήσεις
ημερομηνίας της SQLite). Οι χρόνοι *_local έχουν ISO μορφή με offset (π.χ. +03:00).

Ανανέωση: μια μέρα θεωρείται οριστική όταν κατέβηκε αρκετές μέρες μετά το τέλος της
(FINAL_AFTER_DAYS). Αλλιώς ξανακατεβαίνει, το πολύ μία φορά την ώρα (RECHECK), ώστε να
συμπληρωθούν δεδομένα που δημοσιεύονται αργότερα (π.χ. ERA5 ~5 μέρες καθυστέρηση).
"""
from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta, timezone

import numpy as np
import pandas as pd

from .config import DATA_DIR
from .detect import Drop
from .regions import REGIONS, Region
from .sources import fetch_region
from .weather import dust, era5_clouds, satellite_irradiance

DB_PATH = DATA_DIR / "pvdrops.sqlite"
TS = "%Y-%m-%d %H:%M:%S"

FINAL_AFTER_DAYS = {"pv": 3, "sat": 2, "era5": 7, "dust": 3}
RECHECK = timedelta(hours=1)

# είδος → (πίνακας, στήλες, συνάρτηση λήψης)
WEATHER = {
    "sat": ("irradiance", ["ghi", "ghi_clear", "k"], satellite_irradiance),
    "era5": ("clouds", ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high",
                        "shortwave_radiation"], era5_clouds),
    "dust": ("dust", ["dust", "aerosol_optical_depth"], dust),
}

DROP_COLS = ["day", "start_local", "min_local", "recovery_local", "start_utc", "min_utc",
             "mw_start", "mw_min", "drop_mw", "drop_pct_raw", "drop_pct_norm",
             "minutes_to_min", "duration_min", "ramp_mw_per_min"]
ANALYSIS_COLS = ["cause", "cause_detail", "irr_drop_pct", "cloudy_frac", "k_before", "k_min", "k_spread",
                 "sat_time_min_utc", "era5_cc", "era5_low", "era5_mid", "era5_high", "era5_overcast_frac",
                 "dust_max", "aod_max", "pv_vs_irr_ratio"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS regions (
    key       TEXT PRIMARY KEY,
    name      TEXT NOT NULL,
    grp       TEXT,
    source    TEXT,
    code      TEXT,
    timezone  TEXT,
    min_lat REAL, min_lon REAL, max_lat REAL, max_lon REAL
);
CREATE TABLE IF NOT EXISTS weather_points (
    region TEXT NOT NULL REFERENCES regions(key),
    point  TEXT NOT NULL,
    lat REAL, lon REAL,
    PRIMARY KEY (region, point)
);
CREATE TABLE IF NOT EXISTS generation (
    region   TEXT NOT NULL REFERENCES regions(key),
    series   TEXT NOT NULL,
    time_utc TEXT NOT NULL,
    mw       REAL,
    PRIMARY KEY (region, series, time_utc)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS gen_columns (
    region TEXT NOT NULL REFERENCES regions(key),
    series TEXT NOT NULL,
    ord    INTEGER NOT NULL,
    PRIMARY KEY (region, series)
);
CREATE TABLE IF NOT EXISTS irradiance (
    region TEXT NOT NULL REFERENCES regions(key), point TEXT NOT NULL, time_utc TEXT NOT NULL,
    ghi REAL, ghi_clear REAL, k REAL,
    PRIMARY KEY (region, point, time_utc)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS clouds (
    region TEXT NOT NULL REFERENCES regions(key), point TEXT NOT NULL, time_utc TEXT NOT NULL,
    cloud_cover REAL, cloud_cover_low REAL, cloud_cover_mid REAL, cloud_cover_high REAL,
    shortwave_radiation REAL,
    PRIMARY KEY (region, point, time_utc)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS dust (
    region TEXT NOT NULL REFERENCES regions(key), point TEXT NOT NULL, time_utc TEXT NOT NULL,
    dust REAL, aerosol_optical_depth REAL,
    PRIMARY KEY (region, point, time_utc)
) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS fetch_log (
    kind       TEXT NOT NULL,              -- pv, sat, era5, dust
    region     TEXT NOT NULL REFERENCES regions(key),
    day        TEXT NOT NULL,              -- pv: τοπική μέρα, καιρός: μέρα UTC
    fetched_at TEXT NOT NULL,              -- UTC
    n_rows     INTEGER NOT NULL,
    PRIMARY KEY (kind, region, day)
);
CREATE TABLE IF NOT EXISTS runs (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at     TEXT NOT NULL,          -- UTC
    region         TEXT NOT NULL REFERENCES regions(key),
    start_date     TEXT NOT NULL,
    end_date       TEXT NOT NULL,
    pv_columns     TEXT,                   -- JSON λίστα
    threshold      REAL,
    method         TEXT,
    max_window_h   REAL,
    min_sun_elev   REAL,
    top_n          INTEGER,
    min_mw         REAL,
    resolution_min REAL,
    weather        INTEGER,
    n_drops        INTEGER
);
CREATE TABLE IF NOT EXISTS drops (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    n      INTEGER NOT NULL,
    day TEXT, start_local TEXT, min_local TEXT, recovery_local TEXT, start_utc TEXT, min_utc TEXT,
    mw_start REAL, mw_min REAL, drop_mw REAL, drop_pct_raw REAL, drop_pct_norm REAL,
    minutes_to_min REAL, duration_min REAL, ramp_mw_per_min REAL,
    cause TEXT, cause_detail TEXT, irr_drop_pct REAL, cloudy_frac REAL,
    k_before REAL, k_min REAL, k_spread REAL, sat_time_min_utc TEXT,
    era5_cc REAL, era5_low REAL, era5_mid REAL, era5_high REAL, era5_overcast_frac REAL,
    dust_max REAL, aod_max REAL, pv_vs_irr_ratio REAL,
    PRIMARY KEY (run_id, n)
);
CREATE INDEX IF NOT EXISTS drops_start ON drops(start_utc);

CREATE VIEW IF NOT EXISTS v_drops AS
SELECT d.*, r.created_at, r.region, g.name AS region_name, r.threshold, r.method,
       r.start_date, r.end_date
FROM drops d JOIN runs r ON r.id = d.run_id JOIN regions g ON g.key = r.region;

CREATE VIEW IF NOT EXISTS v_generation AS
SELECT x.region, g.name AS region_name, x.series, x.time_utc, x.mw
FROM generation x JOIN regions g ON g.key = x.region;
"""

_lock = threading.RLock()       # μία εγγραφή τη φορά
_ready = False


# ---------------------------------------------------------------- σύνδεση
@contextmanager
def connect():
    """Σύνδεση με commit στο τέλος (ή rollback σε λάθος). Δημιουργεί τη βάση την πρώτη φορά."""
    global _ready
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(DB_PATH, timeout=30)
    try:
        con.execute("PRAGMA foreign_keys = ON")
        if not _ready:
            with _lock:
                if not _ready:
                    con.execute("PRAGMA journal_mode = WAL")
                    con.executescript(SCHEMA)
                    _sync_regions(con)
                    con.commit()
                    _ready = True
        yield con
        con.commit()
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()


def _sync_regions(con: sqlite3.Connection) -> None:
    con.executemany(
        """INSERT INTO regions (key, name, grp, source, code, timezone, min_lat, min_lon, max_lat, max_lon)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(key) DO UPDATE SET name=excluded.name, grp=excluded.grp, source=excluded.source,
               code=excluded.code, timezone=excluded.timezone, min_lat=excluded.min_lat,
               min_lon=excluded.min_lon, max_lat=excluded.max_lat, max_lon=excluded.max_lon""",
        [(r.key, r.name, r.group, r.source, r.code, r.timezone, *r.bbox) for r in REGIONS.values()])
    con.executemany(
        "INSERT OR REPLACE INTO weather_points (region, point, lat, lon) VALUES (?,?,?,?)",
        [(r.key, p, la, lo) for r in REGIONS.values() for p, (la, lo) in r.points.items()])


# ---------------------------------------------------------------- βοηθητικά
def _now() -> str:
    return datetime.now(timezone.utc).strftime(TS)


def _val(v):
    """Τιμή κατάλληλη για SQLite (NaN → NULL, Timestamp → κείμενο UTC)."""
    if v is None or v is pd.NaT:
        return None
    if isinstance(v, pd.Timestamp):
        return (v.tz_convert("UTC") if v.tz else v).strftime(TS)
    if isinstance(v, (bool, np.bool_)):
        return int(v)
    if isinstance(v, (int, np.integer)):
        return int(v)
    if isinstance(v, (float, np.floating)):
        return float(v) if np.isfinite(v) else None
    return v


def _days(d0: date, d1: date) -> list[date]:
    return [d0 + timedelta(days=n) for n in range((d1 - d0).days + 1)]


def _ranges(days: list[date]) -> list[tuple[date, date]]:
    """Συνεχόμενα διαστήματα από λίστα ημερών: [1,2,3,7,8] → [(1,3), (7,8)]."""
    out: list[tuple[date, date]] = []
    for d in sorted(days):
        if out and d == out[-1][1] + timedelta(days=1):
            out[-1] = (out[-1][0], d)
        else:
            out.append((d, d))
    return out


def _local_bounds(tz: str, d0: date, d1: date) -> tuple[str, str]:
    lo = pd.Timestamp(d0, tz=tz).tz_convert("UTC").strftime(TS)
    hi = pd.Timestamp(d1 + timedelta(days=1), tz=tz).tz_convert("UTC").strftime(TS)
    return lo, hi


def _utc_bounds(day: date) -> tuple[str, str]:
    return f"{day:%Y-%m-%d} 00:00:00", f"{day + timedelta(days=1):%Y-%m-%d} 00:00:00"


def stale_days(con: sqlite3.Connection, kind: str, region_key: str, days: list[date]) -> list[date]:
    """Οι μέρες που πρέπει να (ξανα)κατέβουν: δεν υπάρχουν ή δεν είναι ακόμα οριστικές."""
    if not days:
        return []
    logged = dict(con.execute(
        "SELECT day, fetched_at FROM fetch_log WHERE kind=? AND region=? AND day BETWEEN ? AND ?",
        (kind, region_key, days[0].isoformat(), days[-1].isoformat())).fetchall())
    now = datetime.now(timezone.utc)
    out = []
    for d in days:
        f = logged.get(d.isoformat())
        if f is None:
            out.append(d)
            continue
        fetched = datetime.strptime(f, TS).replace(tzinfo=timezone.utc)
        final_from = datetime.combine(d + timedelta(days=1 + FINAL_AFTER_DAYS[kind]), time.min, tzinfo=timezone.utc)
        if fetched < final_from and now - fetched > RECHECK:
            out.append(d)
    return out


def _log(con: sqlite3.Connection, kind: str, region_key: str, counts: dict[str, int], days: list[date]) -> None:
    now = _now()
    con.executemany(
        "INSERT OR REPLACE INTO fetch_log (kind, region, day, fetched_at, n_rows) VALUES (?,?,?,?,?)",
        [(kind, region_key, d.isoformat(), now, counts.get(d.isoformat(), 0)) for d in days])


# ---------------------------------------------------------------- παραγωγή
def save_generation(region: Region, d0: date, d1: date, gen: pd.DataFrame) -> None:
    """Αντικαθιστά την παραγωγή της περιοχής για τις μέρες d0..d1 (τοπικές)."""
    lo, hi = _local_bounds(region.timezone, d0, d1)
    rows, counts = [], {}
    if gen is not None and not gen.empty:
        idx = pd.DatetimeIndex(gen.index)
        t = idx.tz_convert("UTC").strftime(TS)
        for col in gen.columns:
            v = pd.to_numeric(gen[col], errors="coerce").to_numpy(dtype=float)
            ok = np.isfinite(v)
            rows += [(region.key, str(col), ti, vi) for ti, vi in zip(t[ok], v[ok].tolist())]
        has_value = gen.notna().any(axis=1).to_numpy()
        counts = pd.Series(idx.tz_convert(region.timezone).date[has_value]).astype(str).value_counts().to_dict()
    with _lock, connect() as con:
        con.execute("DELETE FROM generation WHERE region=? AND time_utc>=? AND time_utc<?", (region.key, lo, hi))
        con.executemany("INSERT OR REPLACE INTO generation (region, series, time_utc, mw) VALUES (?,?,?,?)", rows)
        for col in ([] if gen is None else gen.columns):
            con.execute(
                """INSERT OR IGNORE INTO gen_columns (region, series, ord)
                   VALUES (?, ?, (SELECT COALESCE(MAX(ord) + 1, 0) FROM gen_columns WHERE region=?))""",
                (region.key, str(col), region.key))
        _log(con, "pv", region.key, counts, _days(d0, d1))


def read_generation(region: Region, d0: date, d1: date) -> pd.DataFrame:
    """Παραγωγή από τη βάση, σε πλατιά μορφή (μία στήλη ανά σειρά), δείκτης σε τοπική ώρα."""
    lo, hi = _local_bounds(region.timezone, d0, d1)
    with connect() as con:
        df = pd.read_sql_query(
            "SELECT series, time_utc, mw FROM generation WHERE region=? AND time_utc>=? AND time_utc<?",
            con, params=(region.key, lo, hi))
        order = [r[0] for r in con.execute("SELECT series FROM gen_columns WHERE region=? ORDER BY ord",
                                           (region.key,))]
    if df.empty:
        return pd.DataFrame()
    wide = df.pivot(index="time_utc", columns="series", values="mw")
    wide.index = pd.to_datetime(wide.index, utc=True).tz_convert(region.timezone)
    wide = wide.sort_index()
    cols = [c for c in order if c in wide.columns] + [c for c in wide.columns if c not in order]
    wide = wide[cols].astype(float)
    wide.columns.name = None
    wide.index.name = None
    return wide


def get_generation(region: Region, d0: date, d1: date, api_key: str = "") -> tuple[pd.DataFrame, list[str]]:
    """Κατεβάζει μόνο τις μέρες που λείπουν ή δεν είναι οριστικές, και επιστρέφει όλη την περίοδο."""
    with connect() as con:
        stale = stale_days(con, "pv", region.key, _days(d0, d1))
    warnings = []
    for a, b in _ranges(stale):
        try:
            gen = fetch_region(region, a, b, api_key=api_key, use_cache=False)
        except Exception as e:
            warnings.append(f"{a:%d/%m/%Y}–{b:%d/%m/%Y}: {e}")
            continue
        save_generation(region, a, b, gen)
    return read_generation(region, d0, d1), warnings


# ---------------------------------------------------------------- καιρός
def save_weather(kind: str, region_key: str, day: date, df: pd.DataFrame | None) -> None:
    table, cols, _ = WEATHER[kind]
    lo, hi = _utc_bounds(day)
    rows = []
    if df is not None and not df.empty:
        t = pd.DatetimeIndex(df["time"]).tz_convert("UTC").strftime(TS)
        vals = df.reindex(columns=cols).apply(pd.to_numeric, errors="coerce").to_numpy(dtype=float)
        for ti, p, row in zip(t, df["point"], vals):
            rows.append((region_key, str(p), ti, *[float(x) if np.isfinite(x) else None for x in row]))
    with _lock, connect() as con:
        con.execute(f"DELETE FROM {table} WHERE region=? AND time_utc>=? AND time_utc<?", (region_key, lo, hi))
        con.executemany(
            f"INSERT OR REPLACE INTO {table} (region, point, time_utc, {', '.join(cols)}) "
            f"VALUES (?,?,?,{','.join('?' * len(cols))})", rows)
        _log(con, kind, region_key, {day.isoformat(): len(rows)}, [day])


def read_weather(kind: str, region_key: str, day: date) -> pd.DataFrame:
    """Πίνακας time (UTC), point, μεταβλητές – ίδια μορφή με τις συναρτήσεις του weather.py."""
    table, cols, _ = WEATHER[kind]
    lo, hi = _utc_bounds(day)
    with connect() as con:
        df = pd.read_sql_query(
            f"SELECT time_utc, point, {', '.join(cols)} FROM {table} "
            "WHERE region=? AND time_utc>=? AND time_utc<? ORDER BY point, time_utc",
            con, params=(region_key, lo, hi))
    df[cols] = df[cols].apply(pd.to_numeric, errors="coerce")
    df.insert(0, "time", pd.to_datetime(df.pop("time_utc"), utc=True))
    return df


def get_weather(region: Region, day: date) -> dict:
    """Δορυφόρος, ERA5 και σκόνη για μία μέρα (UTC). Κατεβάζει μόνο ό,τι λείπει ή δεν είναι οριστικό."""
    with connect() as con:
        stale = {k for k in WEATHER if stale_days(con, k, region.key, [day])}
    out, errors = {}, {}
    for kind, (_, _, fn) in WEATHER.items():
        err = None
        if kind in stale:
            try:
                save_weather(kind, region.key, day, fn(region.points, day, day, use_cache=False))
            except Exception as e:  # π.χ. ERA5 δεν έχει ακόμα δεδομένα
                err = str(e)[:300]
        df = read_weather(kind, region.key, day)
        out[kind] = df if not df.empty else None
        if err and out[kind] is None:
            errors[kind] = err
    out["errors"] = errors
    return out


# ---------------------------------------------------------------- αποτελέσματα
def save_run(region: Region, d0: date, d1: date, params: dict, stats: dict,
             drops: list[Drop], analyses: list[dict]) -> int:
    with _lock, connect() as con:
        cur = con.execute(
            """INSERT INTO runs (created_at, region, start_date, end_date, pv_columns, threshold, method,
                   max_window_h, min_sun_elev, top_n, min_mw, resolution_min, weather, n_drops)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (_now(), region.key, d0.isoformat(), d1.isoformat(),
             json.dumps(params["pv_cols"], ensure_ascii=False), _val(params["threshold"]), params["method"],
             _val(params["max_window"]), _val(params["min_elev"]), _val(params["top_n"]),
             _val(stats["min_mw"]), _val(stats["resolution_min"]), int(bool(params["weather"])), len(drops)))
        run_id = cur.lastrowid
        rows = []
        for n, (d, a) in enumerate(zip(drops, analyses)):
            base = [d.day, d.start_local.isoformat(), d.min_local.isoformat(),
                    d.recovery_local.isoformat() if d.recovery_local is not None else None,
                    d.start_utc.strftime(TS), d.min_utc.strftime(TS),
                    d.mw_start, d.mw_min, d.drop_mw, d.drop_pct_raw, d.drop_pct_norm,
                    d.minutes_to_min, d.duration_min, d.ramp_mw_per_min]
            rows.append((run_id, n, *[_val(v) for v in base], *[_val(a.get(c)) for c in ANALYSIS_COLS]))
        cols = ["run_id", "n", *DROP_COLS, *ANALYSIS_COLS]
        con.executemany(f"INSERT INTO drops ({', '.join(cols)}) VALUES ({','.join('?' * len(cols))})", rows)
    return run_id


def update_drop_analysis(run_id: int, n: int, analysis: dict) -> None:
    """Συμπληρώνει την ανάλυση καιρού μίας πτώσης (όταν έγινε αργότερα από την «Ανάλυση ημέρας»)."""
    with _lock, connect() as con:
        con.execute(f"UPDATE drops SET {', '.join(f'{c}=?' for c in ANALYSIS_COLS)} WHERE run_id=? AND n=?",
                    (*[_val(analysis.get(c)) for c in ANALYSIS_COLS], run_id, n))


def list_runs(limit: int = 50) -> list[dict]:
    with connect() as con:
        con.row_factory = sqlite3.Row
        rows = con.execute(
            """SELECT r.*, g.name AS region_name FROM runs r JOIN regions g ON g.key = r.region
               ORDER BY r.id DESC LIMIT ?""", (limit,)).fetchall()
    return [dict(r) for r in rows]


def stats() -> dict:
    """Πλήθος γραμμών ανά πίνακα (για έλεγχο)."""
    with connect() as con:
        return {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("regions", "weather_points", "generation", "irradiance", "clouds", "dust",
                          "fetch_log", "runs", "drops")}
