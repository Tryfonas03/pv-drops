"""Λήψη παραγωγής από κάθε πηγή → ίδια μορφή με την Κύπρο.

Κάθε συνάρτηση επιστρέφει DataFrame με δείκτη σε ΤΟΠΙΚΗ ώρα της περιοχής και στήλες σε MW.
Η στήλη "Φωτοβολταϊκά (MW)" είναι η σειρά που χρησιμοποιεί η εύρεση drops.

Σύμβαση χρόνου: κάθε τιμή αντιστοιχεί στην αρχή του διαστήματος (όπως Energy-Charts, CAISO,
Open Electricity, Okinawa). Η EIA δίνει «ώρα που λήγει» σε UTC, οπότε αφαιρείται 1 ώρα.
"""
from __future__ import annotations

import hashlib
import io
import json
import re
import time
from datetime import date, timedelta
from urllib.parse import urlencode

import pandas as pd
import requests

from .config import CACHE_DIR, HEADERS
from .regions import Region
from .tsoc import fetch_generation, guess_pv_column

PV_COL = "Φωτοβολταϊκά (MW)"
SRC_CACHE = CACHE_DIR / "sources"


def _http_get(url: str, params: dict | None = None, headers: dict | None = None,
              binary: bool = False, use_cache: bool = True, retries: int = 4,
              cache_ok=lambda content: True):
    """GET με επανάληψη (σέβεται το Retry-After σε HTTP 429).

    use_cache=True: διαβάζει/γράφει αντίγραφο στο cache/sources. Το web app δεν το χρησιμοποιεί
    (κρατά τα δεδομένα στη βάση SQLite, βλ. db.py).
    """
    full = url + ("?" + urlencode(params, doseq=True) if params else "")
    path = SRC_CACHE / (hashlib.md5(full.encode()).hexdigest() + (".bin" if binary else ".txt"))
    if use_cache and path.exists():
        return path.read_bytes() if binary else path.read_text(encoding="utf-8")
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, params=params, headers={**HEADERS, **(headers or {})}, timeout=90)
            if r.status_code == 200:
                content = r.content if binary else r.text
                if use_cache and cache_ok(content):
                    SRC_CACHE.mkdir(parents=True, exist_ok=True)
                    if binary:
                        path.write_bytes(content)
                    else:
                        path.write_text(content, encoding="utf-8")
                return content
            last = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code == 429:
                time.sleep(min(90, float(r.headers.get("Retry-After", 30))))
                continue
            if r.status_code in (400, 401, 403, 404):
                break
        except requests.RequestException as e:  # pragma: no cover
            last = str(e)
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{url}: {last}")


def _chunks(start: date, end: date, days: int):
    d = start
    while d <= end:
        e = min(end, d + timedelta(days=days - 1))
        yield d, e
        d = e + timedelta(days=1)


def _finish(s: pd.Series, tz: str, start: date, end: date, name: str = PV_COL) -> pd.DataFrame:
    s = pd.to_numeric(s, errors="coerce")
    s.index = pd.DatetimeIndex(s.index).tz_convert(tz)
    s = s[~s.index.duplicated(keep="first")].sort_index()
    lo, hi = pd.Timestamp(start, tz=tz), pd.Timestamp(end + timedelta(days=1), tz=tz)
    s = s[(s.index >= lo) & (s.index < hi)].clip(lower=0)
    return s.rename(name).to_frame()


# ---- Energy-Charts (Ευρώπη) ------------------------------------------------
EC_URL = "https://api.energy-charts.info/v2/public_power"


def fetch_energy_charts(country: str, tz: str, start: date, end: date, progress=None,
                        use_cache: bool = True) -> pd.DataFrame:
    parts = []
    chunks = list(_chunks(start, end, 31))
    for n, (a, b) in enumerate(chunks):
        txt = _http_get(EC_URL, {"country": country, "start": a.isoformat(), "end": b.isoformat()},
                        use_cache=use_cache)
        js = json.loads(txt)
        rows = js.get("data", [])
        if not rows:
            continue
        idx = pd.to_datetime([r["timestamp"] for r in rows], utc=True)
        vals = pd.DataFrame([r.get("values", {}) for r in rows], index=idx)
        solar = [c for c in vals.columns if c.startswith("solar")]
        if not solar:
            raise RuntimeError(f"Το Energy-Charts δεν έχει σειρά Solar για «{country}».")
        df = pd.DataFrame({PV_COL: vals[solar].sum(axis=1, min_count=1)})
        if "load" in vals.columns:
            df["Ζήτηση (MW)"] = vals["load"]
        parts.append(df)
        if progress:
            progress((n + 1) / len(chunks))
    if not parts:
        return pd.DataFrame()
    df = pd.concat(parts)
    out = _finish(df[PV_COL], tz, start, end)
    if "Ζήτηση (MW)" in df:
        out = out.join(_finish(df["Ζήτηση (MW)"], tz, start, end, "Ζήτηση (MW)"))
    return out


# ---- CAISO (Καλιφόρνια) -----------------------------------------------------
CAISO_URL = "https://www.caiso.com/outlook/history/{d:%Y%m%d}/fuelsource.csv"


def fetch_caiso(tz: str, start: date, end: date, progress=None, use_cache: bool = True) -> pd.DataFrame:
    parts, days = [], (end - start).days + 1
    for n in range(days):
        d = start + timedelta(days=n)
        try:
            txt = _http_get(CAISO_URL.format(d=d), cache_ok=lambda c: "Solar" in c, use_cache=use_cache)
        except RuntimeError:
            continue
        df = pd.read_csv(io.StringIO(txt))
        tcol = next((c for c in df.columns if c.strip().lower() == "time"), df.columns[0])
        scol = next((c for c in df.columns if c.strip().lower() == "solar"), None)
        if scol is None:
            continue
        t = pd.to_datetime(d.isoformat() + " " + df[tcol].astype(str).str.strip(), errors="coerce")
        s = pd.Series(df[scol].to_numpy(), index=t).dropna()
        s.index = s.index.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward")
        parts.append(s[~s.index.isna()])
        if progress:
            progress((n + 1) / days)
    if not parts:
        raise RuntimeError("Το CAISO δεν έδωσε αρχεία για αυτές τις μέρες "
                           f"(π.χ. {CAISO_URL.format(d=start)}).")
    return _finish(pd.concat(parts), tz, start, end)


# ---- Open Electricity (Αυστραλία) ----------------------------------------------
OE_URL = "https://api.openelectricity.org.au/v4/data/network/{net}"


def fetch_open_electricity(code: str, tz: str, start: date, end: date, api_key: str,
                           progress=None, use_cache: bool = True) -> pd.DataFrame:
    if not api_key:
        raise RuntimeError("Χρειάζεται δωρεάν κλειδί Open Electricity (platform.openelectricity.org.au).")
    net = "WEM" if code == "WEM" else "NEM"
    utility, rooftop = [], []
    chunks = list(_chunks(start, end, 7))
    for n, (a, b) in enumerate(chunks):
        params = {"metrics": "power", "interval": "5m",
                  "date_start": f"{a}T00:00:00", "date_end": f"{b + timedelta(days=1)}T00:00:00",
                  "fueltech": ["solar_utility", "solar_rooftop"], "secondary_grouping": "fueltech"}
        if net == "NEM":
            params.update({"network_region": code, "primary_grouping": "network_region"})
        js = json.loads(_http_get(OE_URL.format(net=net), params,
                                  headers={"Authorization": f"Bearer {api_key}"}, use_cache=use_cache))
        for ts in js.get("data", []):
            for res in ts.get("results", []):
                pts = [(p[0], p[1]) for p in res.get("data", []) if p and p[1] is not None]
                if not pts:
                    continue
                s = pd.Series([v for _, v in pts], index=pd.to_datetime([t for t, _ in pts], utc=True))
                label = (json.dumps(res.get("columns", {})) + res.get("name", "")).lower()
                (rooftop if "rooftop" in label else utility).append(s)
        if progress:
            progress((n + 1) / len(chunks))
    if not utility and not rooftop:
        return pd.DataFrame()
    u = pd.concat(utility).groupby(level=0).sum() if utility else None
    r = pd.concat(rooftop).groupby(level=0).sum() if rooftop else None
    grid = (u.index if u is not None else r.index)
    if u is not None and r is not None:
        grid = u.index.union(r.index)
    total = pd.Series(0.0, index=grid)
    if u is not None:
        total = total.add(u.reindex(grid).interpolate(limit=2), fill_value=0)
    if r is not None:  # οι στέγες είναι ανά 30 λεπτά → γραμμική παρεμβολή στα 5 λεπτά
        total = total.add(r.reindex(grid).interpolate(method="time", limit=6), fill_value=0)
    out = _finish(total, tz, start, end)
    if u is not None:
        out = out.join(_finish(u, tz, start, end, "Μεγάλα πάρκα (MW)"))
    if r is not None:
        out = out.join(_finish(r, tz, start, end, "Στέγες (MW)"))
    return out


# ---- EIA (ΗΠΑ) ------------------------------------------------------------------
EIA_URL = "https://api.eia.gov/v2/electricity/rto/fuel-type-data/data/"


def fetch_eia(code: str, tz: str, start: date, end: date, api_key: str, progress=None,
              use_cache: bool = True) -> pd.DataFrame:
    if not api_key:
        raise RuntimeError("Χρειάζεται δωρεάν κλειδί EIA (eia.gov/opendata/register.php).")
    rows = []
    chunks = list(_chunks(start - timedelta(days=1), end + timedelta(days=1), 60))
    for n, (a, b) in enumerate(chunks):
        params = {"api_key": api_key, "frequency": "hourly", "data[0]": "value",
                  "facets[respondent][]": code, "facets[fueltype][]": "SUN",
                  "start": f"{a}T00", "end": f"{b}T23",
                  "sort[0][column]": "period", "sort[0][direction]": "asc", "length": 5000}
        js = json.loads(_http_get(EIA_URL, params, use_cache=use_cache))
        rows += js.get("response", {}).get("data", [])
        if progress:
            progress((n + 1) / len(chunks))
    if not rows:
        return pd.DataFrame()
    t = pd.to_datetime([r["period"] for r in rows], format="%Y-%m-%dT%H", utc=True) - pd.Timedelta(hours=1)
    s = pd.Series([r.get("value") for r in rows], index=t)
    return _finish(s, tz, start, end)


# ---- Ιαπωνία: εταιρείες δικτύου (エリア需給実績, μηνιαίο CSV) ------------------------
# Κωδικός περιοχής → URL ({ym} = YYYYMM). Όλα έχουν την ίδια εθνική μορφή.
JP_URLS = {
    "01": "https://www.hepco.co.jp/network/con_service/public_document/supply_demand_results/csv/eria_jukyu_{ym}_01.csv",
    "02": "https://setsuden.nw.tohoku-epco.co.jp/common/demand/eria_jukyu_{ym}_02.csv",
    "03": "https://www.tepco.co.jp/forecast/html/images/eria_jukyu_{ym}_03.csv",
    "05": "https://www.rikuden.co.jp/nw/denki-yoho/csv/eria_jukyu_{ym}_05.csv",
    "06": "https://www.kansai-td.co.jp/interchange/denkiyoho/area-performance/eria_jukyu_{ym}_06.csv",
    "07": "https://www.energia.co.jp/nw/jukyuu/sys/eria_jukyu_{ym}_07.csv",
    "08": "https://www.yonden.co.jp/nw/supply_demand/csv/eria_jukyu_{ym}_08.csv",
    "09": "https://www.kyuden.co.jp/td_area_jukyu/csv/eria_jukyu_{ym}_09.csv",
    "10": "https://www.okiden.co.jp/business-support/service/supply-and-demand/csv/eria_jukyu_{ym}_10.csv",
}
OKIDEN_URL = JP_URLS["10"]


def parse_okiden_csv(raw: bytes) -> pd.Series:
    """Εθνική μορφή エリア需給実績: γραμμές με DATE, TIME, …, 太陽光発電実績, …"""
    text = None
    for enc in ("cp932", "shift_jis", "utf-8-sig", "utf-8"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise RuntimeError("Άγνωστη κωδικοποίηση αρχείου Okinawa.")
    lines = text.splitlines()
    h = next((i for i, l in enumerate(lines) if "太陽光" in l and ("DATE" in l.upper() or "日付" in l or "時刻" in l)), None)
    if h is None:
        h = next((i for i, l in enumerate(lines) if "太陽光" in l), None)
    if h is None:
        raise RuntimeError("Δεν βρέθηκε στήλη 太陽光 στο αρχείο Okinawa.")
    pre = "\n".join(lines[:h + 1])
    factor = 10.0 if "万kW" in pre else (0.001 if re.search(r"\bkW\b", pre) and "MW" not in pre else 1.0)
    df = pd.read_csv(io.StringIO("\n".join(lines[h:])))
    cols = list(df.columns)
    dcol = next((c for c in cols if "DATE" in str(c).upper() or "日付" in str(c) or "年月日" in str(c)), cols[0])
    tcol = next((c for c in cols if "TIME" in str(c).upper() or "時刻" in str(c)), cols[1])
    pv_cands = [c for c in cols if "太陽光" in str(c) and "制御" not in str(c) and "抑制" not in str(c)]
    pcol = next((c for c in pv_cands if "実績" in str(c)), pv_cands[0] if pv_cands else None)
    if pcol is None:
        raise RuntimeError("Δεν βρέθηκε στήλη παραγωγής 太陽光.")
    tt = df[tcol].astype(str).str.extract(r"(\d{1,2}:\d{2})")[0]
    t = pd.to_datetime(df[dcol].astype(str).str.strip() + " " + tt, errors="coerce")
    s = pd.Series(pd.to_numeric(df[pcol], errors="coerce").to_numpy() * factor, index=t)
    return s[s.index.notna()]


def fetch_japan(area: str, tz: str, start: date, end: date, progress=None, use_cache: bool = True) -> pd.DataFrame:
    if area not in JP_URLS:
        raise RuntimeError(f"Άγνωστη ιαπωνική περιοχή δικτύου: {area}")
    months = pd.period_range(start, end, freq="M")
    parts = []
    for n, m in enumerate(months):
        raw = _http_get(JP_URLS[area].format(ym=f"{m.year}{m.month:02d}"), binary=True, use_cache=use_cache)
        s = parse_okiden_csv(raw)
        s.index = s.index.tz_localize(tz)
        parts.append(s)
        if progress:
            progress((n + 1) / len(months))
    if not parts:
        return pd.DataFrame()
    return _finish(pd.concat(parts), tz, start, end)


def fetch_okinawa(tz: str, start: date, end: date, progress=None, use_cache: bool = True) -> pd.DataFrame:
    return fetch_japan("10", tz, start, end, progress, use_cache)


# ---- CSV του χρήστη ------------------------------------------------------------
def read_any_csv(raw: bytes) -> pd.DataFrame:
    text = None
    for enc in ("utf-8-sig", "cp1253", "cp932", "latin-1"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    sep = ";" if text.count(";") > text.count(",") else ","
    return pd.read_csv(io.StringIO(text), sep=sep)


def parse_user_csv(raw: bytes, time_col: str, pv_cols: list[str], tz: str, in_utc: bool,
                   unit_factor: float = 1.0) -> pd.Series:
    df = read_any_csv(raw)
    t = pd.to_datetime(df[time_col], errors="coerce", dayfirst=True)
    s = pd.Series(df[pv_cols].apply(pd.to_numeric, errors="coerce").sum(axis=1, min_count=1).to_numpy()
                  * unit_factor, index=t)
    s = s[s.index.notna()]
    if s.index.tz is None:
        s.index = (s.index.tz_localize("UTC") if in_utc
                   else s.index.tz_localize(tz, ambiguous="NaT", nonexistent="shift_forward"))
    return s[s.index.notna()].tz_convert(tz)


# ---- ενιαία είσοδος ----------------------------------------------------------------
def fetch_region(region: Region, start: date, end: date, api_key: str = "", progress=None,
                 use_cache: bool = True) -> pd.DataFrame:
    """Παραγωγή της περιοχής σε τοπική ώρα. Για την Κύπρο επιστρέφει όλες τις στήλες του ΔΣΜΚ."""
    src, tz, c = region.source, region.timezone, use_cache
    if src == "tsoc":
        return fetch_generation(start, end, use_cache=c, progress=progress)
    if src == "ec":
        return fetch_energy_charts(region.code, tz, start, end, progress, use_cache=c)
    if src == "caiso":
        return fetch_caiso(tz, start, end, progress, use_cache=c)
    if src == "oe":
        return fetch_open_electricity(region.code, tz, start, end, api_key, progress, use_cache=c)
    if src == "eia":
        return fetch_eia(region.code, tz, start, end, api_key, progress, use_cache=c)
    if src == "jp":
        return fetch_japan(region.code, tz, start, end, progress, use_cache=c)
    raise RuntimeError("Για αυτή την περιοχή ανέβασε δικό σου αρχείο CSV.")


def default_pv_columns(df: pd.DataFrame) -> list[str]:
    if PV_COL in df.columns:
        return [PV_COL]
    g = guess_pv_column(list(df.columns))
    return [g] if g else []


def resolution_min(s: pd.Series) -> float:
    d = s.dropna().index.to_series().diff().dropna()
    return float(d.median().total_seconds() / 60) if len(d) else float("nan")
