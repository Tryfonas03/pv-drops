"""Καιρικά δεδομένα για σύγκριση με τα drops.

1. Ακτινοβολία από δορυφόρο (Open-Meteo Satellite Radiation API, EUMETSAT, 10–15 λεπτά)
   σε πολλά σημεία του νησιού → δείκτης καθαρού ουρανού k = GHI / GHI_clear ανά σημείο.
   Από τα σημεία βγαίνει αν η νέφωση ήταν καθολική (overcast) ή διάσπαρτη.
2. Ποσοστό νέφωσης (Open-Meteo Historical, ERA5, ωριαίο): συνολική, χαμηλή, μέση, υψηλή.
3. Σκόνη (Open-Meteo Air Quality, CAMS, ωριαίο): dust (μg/m³) και aerosol optical depth.
4. Δορυφορική εικόνα: Meteosat MTG (EUMETSAT EUMETView WMS), Himawari / GOES (NASA GIBS).

Όλοι οι χρόνοι ζητούνται και επιστρέφονται σε UTC.
"""
from __future__ import annotations

import hashlib
import io
import json
import time
from datetime import date, timedelta
from urllib.parse import urlencode

import numpy as np
import pandas as pd
import requests

from .config import CACHE_DIR
from .solar import clear_sky_ghi

WX_CACHE = CACHE_DIR / "weather"
SAT_URL = "https://satellite-api.open-meteo.com/v1/archive"
ERA5_URL = "https://archive-api.open-meteo.com/v1/archive"
AQ_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
WMS_URL = "https://view.eumetsat.int/geoserver/wms"
EUMETVIEW_URL = "https://view.eumetsat.int/productviewer?v=default"
GIBS_URL = "https://gibs.earthdata.nasa.gov/wms/epsg4326/best/wms.cgi"


# ---- αριθμητικά καιρικά δεδομένα (Open-Meteo) ---------------------------------
def _get_json(url: str, params: dict, use_cache: bool = True) -> object:
    key = hashlib.md5((url + "?" + urlencode(sorted(params.items()))).encode()).hexdigest()
    path = WX_CACHE / f"{key}.json"
    if use_cache and path.exists():
        return json.loads(path.read_text())
    last = None
    for attempt in range(3):
        try:
            r = requests.get(url, params=params, timeout=90)
            if r.status_code == 200:
                data = r.json()
                if use_cache:
                    WX_CACHE.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(data))
                return data
            last = f"HTTP {r.status_code}: {r.text[:300]}"
            if r.status_code == 400:
                break
        except requests.RequestException as e:  # pragma: no cover
            last = str(e)
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"Αποτυχία λήψης {url}: {last}")


def _points_params(points: dict[str, tuple[float, float]]) -> dict:
    lats = ",".join(f"{v[0]:.4f}" for v in points.values())
    lons = ",".join(f"{v[1]:.4f}" for v in points.values())
    return {"latitude": lats, "longitude": lons}


def _to_long(data, points: dict, variables: list[str]) -> pd.DataFrame:
    """Μετατρέπει απάντηση Open-Meteo (μία ή πολλές τοποθεσίες) σε πίνακα: time, point, μεταβλητές."""
    items = data if isinstance(data, list) else [data]
    names = list(points.keys())
    frames = []
    for n, item in enumerate(items):
        block = None
        for key in ("minutely_15", "minutely_10", "hourly"):
            if isinstance(item.get(key), dict) and "time" in item[key]:
                block = item[key]
                break
        if block is None:
            continue
        df = pd.DataFrame({"time": pd.to_datetime(block["time"], utc=True)})
        for v in variables:
            if v in block:
                df[v] = pd.to_numeric(pd.Series(block[v]), errors="coerce")
        df["point"] = names[n] if n < len(names) else f"p{n}"
        frames.append(df)
    if not frames:
        return pd.DataFrame(columns=["time", "point", *variables])
    return pd.concat(frames, ignore_index=True)


def satellite_irradiance(points: dict, start: date, end: date, use_cache: bool = True) -> pd.DataFrame:
    """Ακτινοβολία GHI από δορυφόρο ανά σημείο, στην ανάλυση του δορυφόρου (10–15 λεπτά).

    Επιστρέφει: time (UTC), point, ghi, ghi_clear, k (δείκτης καθαρού ουρανού).
    """
    base = {**_points_params(points), "start_date": start.isoformat(), "end_date": end.isoformat(),
            "models": "satellite_radiation_seamless", "temporal_resolution": "native",
            "timezone": "GMT"}
    data, var = None, None
    for v in ("shortwave_radiation_instant", "shortwave_radiation"):
        try:
            data = _get_json(SAT_URL, {**base, "hourly": v}, use_cache)
            var = v
            break
        except RuntimeError:
            continue
    if data is None:
        raise RuntimeError("Η υπηρεσία ακτινοβολίας από δορυφόρο δεν απάντησε.")
    df = _to_long(data, points, [var]).rename(columns={var: "ghi"})
    if df.empty:
        return df
    if var == "shortwave_radiation":
        # μέση τιμή του προηγούμενου διαστήματος → την αντιστοιχούμε στο μέσο του διαστήματος
        step = df.groupby("point")["time"].diff().median()
        if pd.notna(step):
            df["time"] = df["time"] - step / 2
    out = []
    for name, g in df.groupby("point"):
        lat, lon = points[name]
        g = g.copy()
        g["ghi_clear"] = clear_sky_ghi(pd.DatetimeIndex(g["time"]), lat, lon)
        out.append(g)
    df = pd.concat(out, ignore_index=True)
    df["k"] = np.where(df["ghi_clear"] > 50, df["ghi"] / df["ghi_clear"], np.nan)
    df["k"] = df["k"].clip(0, 1.3)
    return df


def era5_clouds(points: dict, start: date, end: date, use_cache: bool = True) -> pd.DataFrame:
    vars_ = ["cloud_cover", "cloud_cover_low", "cloud_cover_mid", "cloud_cover_high", "shortwave_radiation"]
    params = {**_points_params(points), "start_date": start.isoformat(), "end_date": end.isoformat(),
              "hourly": ",".join(vars_), "timezone": "GMT"}
    return _to_long(_get_json(ERA5_URL, params, use_cache), points, vars_)


def dust(points: dict, start: date, end: date, use_cache: bool = True) -> pd.DataFrame:
    vars_ = ["dust", "aerosol_optical_depth"]
    params = {**_points_params(points), "start_date": start.isoformat(), "end_date": end.isoformat(),
              "hourly": ",".join(vars_), "timezone": "GMT"}
    return _to_long(_get_json(AQ_URL, params, use_cache), points, vars_)


def day_range(drops_days: list[str]) -> tuple[date, date]:
    ds = sorted(pd.to_datetime(drops_days).date)
    return ds[0] - timedelta(days=0), ds[-1] + timedelta(days=1)


# ---- δορυφορικές εικόνες ---------------------------------------------------
# (δορυφόρος, λίστα (layer, περιγραφή), βήμα λεπτών, σύνδεσμος αρχείου)
SATELLITES = {
    "mtg": ("Meteosat MTG (EUMETSAT)", [("rgb_truecolour", "Φυσικό χρώμα"), ("rgb_dust", "Σκόνη (ματζέντα = σκόνη)"),
                                        ("rgb_cloudtype", "Τύπος νεφών"), ("rgb_geocolour", "GeoColour")],
            10, EUMETVIEW_URL),
    "himawari": ("Himawari-9 (JMA) μέσω NASA GIBS",
                 [("Himawari_AHI_Band3_Red_Visible_1km", "Ορατό (κόκκινο κανάλι)"),
                  ("Himawari_AHI_Band13_Clean_Infrared", "Υπέρυθρο (νύχτα/μέρα)")],
                 10, "https://slider.cira.colostate.edu/?sat=himawari&sec=full_disk"),
    "goes-east": ("GOES-19 East (NOAA) μέσω NASA GIBS",
                  [("GOES-East_ABI_GeoColor", "GeoColor"), ("GOES-East_ABI_Band13_Clean_Infrared", "Υπέρυθρο")],
                  10, "https://slider.cira.colostate.edu/?sat=goes-19&sec=full_disk"),
    "goes-west": ("GOES-18 West (NOAA) μέσω NASA GIBS",
                  [("GOES-West_ABI_GeoColor", "GeoColor"), ("GOES-West_ABI_Band13_Clean_Infrared", "Υπέρυθρο")],
                  10, "https://slider.cira.colostate.edu/?sat=goes-18&sec=full_disk"),
}


def satellite_for(lon: float) -> str:
    """Ποιος γεωστατικός δορυφόρος βλέπει καλύτερα την περιοχή (από το γεωγραφικό μήκος)."""
    if lon > 75 or lon < -165:
        return "himawari"
    if lon < -105:
        return "goes-west"
    if lon < -50:
        return "goes-east"
    return "mtg"


def satellite_time(t_utc: pd.Timestamp, step_min: int = 10) -> pd.Timestamp:
    """Η πλησιέστερη χρονική στιγμή σάρωσης του δορυφόρου (MTG: κάθε 10 λεπτά)."""
    t = pd.Timestamp(t_utc).tz_convert("UTC")
    return t.round(f"{step_min}min")


def wms_image_url(t_utc: pd.Timestamp, bbox: tuple[float, float, float, float], layer: str = "rgb_truecolour",
                  ns: str = "mtg_fd", width: int = 900, coastline: bool = True) -> str:
    """URL για δορυφορική εικόνα της περιοχής τη συγκεκριμένη στιγμή (UTC), από EUMETView."""
    min_lat, min_lon, max_lat, max_lon = bbox
    height = int(round(width * (max_lat - min_lat) / (max_lon - min_lon)))
    layers = f"{ns}:{layer}" + (",backgrounds:ne_10m_coastline" if coastline else "")
    params = {
        "service": "WMS", "version": "1.3.0", "request": "GetMap",
        "layers": layers, "styles": "," if coastline else "",
        "crs": "EPSG:4326",  # WMS 1.3.0 + EPSG:4326 → bbox με σειρά lat,lon
        "bbox": f"{min_lat},{min_lon},{max_lat},{max_lon}",
        "width": width, "height": height, "format": "image/png", "transparent": "false",
        "time": satellite_time(t_utc).strftime("%Y-%m-%dT%H:%M:00Z"),
    }
    return f"{WMS_URL}?{urlencode(params)}"


def image_url(sat: str, layer: str, t_utc: pd.Timestamp, bbox, width: int = 900) -> str:
    if sat == "mtg":
        return wms_image_url(t_utc, bbox, layer=layer, ns="mtg_fd", width=width)
    min_lat, min_lon, max_lat, max_lon = bbox
    height = max(200, int(round(width * (max_lat - min_lat) / (max_lon - min_lon))))
    params = {"SERVICE": "WMS", "REQUEST": "GetMap", "VERSION": "1.3.0", "LAYERS": layer,
              "CRS": "EPSG:4326", "BBOX": f"{min_lat},{min_lon},{max_lat},{max_lon}",
              "WIDTH": width, "HEIGHT": min(height, 1400), "FORMAT": "image/png",
              "TIME": satellite_time(t_utc).strftime("%Y-%m-%dT%H:%M:00Z")}
    return f"{GIBS_URL}?{urlencode(params)}"


def fetch_image(url: str, use_cache: bool = True) -> bytes | None:
    """Κατεβάζει την εικόνα. Αν αποτύχει με ακτογραμμή, ξαναδοκιμάζει χωρίς."""
    WX_CACHE.mkdir(parents=True, exist_ok=True)
    path = WX_CACHE / (hashlib.md5(url.encode()).hexdigest() + ".png")
    if use_cache and path.exists():
        return path.read_bytes()
    for u in (url, url.replace("%2Cbackgrounds%3Ane_10m_coastline", "").replace("&styles=%2C", "&styles=")):
        try:
            r = requests.get(u, timeout=60)
            if r.status_code == 200 and r.headers.get("content-type", "").startswith("image"):
                path.write_bytes(r.content)
                return r.content
        except requests.RequestException:  # pragma: no cover
            pass
    return None


def image_is_blank(png: bytes) -> bool:
    """Το GIBS επιστρέφει γκρι/διάφανη εικόνα όταν δεν έχει δεδομένα (π.χ. παλιές ημερομηνίες)."""
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(png)).convert("L").resize((40, 40))
        px_ = np.asarray(im, dtype=float)
        return float(px_.std()) < 2.0
    except Exception:
        return False
