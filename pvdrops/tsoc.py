"""Λήψη της παραγωγής από τη σελίδα του ΔΣΜΚ (tsoc.org.cy).

Η σελίδα «Archive – Total daily system generation on the transmission system» δείχνει
έναν πίνακα HTML ανά 15 λεπτά, σε τοπική ώρα Κύπρου (EET/EEST), χωρίς κουμπί εξαγωγής.
Φέρνουμε παράθυρα των 7 ημερών και τα ενώνουμε. Οι σελίδες αποθηκεύονται στον φάκελο
cache/tsoc ώστε να μη ζητούνται ξανά.
"""
from __future__ import annotations

import hashlib
import re
import time
from datetime import date, timedelta

import numpy as np
import pandas as pd
import requests
from bs4 import BeautifulSoup

from .config import CACHE_DIR, HEADERS

BASE_URL = ("https://tsoc.org.cy/electrical-system/"
            "archive-total-daily-system-generation-on-the-transmission-system/")
TZ = "Asia/Nicosia"
TSOC_CACHE = CACHE_DIR / "tsoc"

_DATE_RE = re.compile(r"(\d{1,2}[/-]\d{1,2}[/-]\d{4}|\d{4}-\d{2}-\d{2})")
_TIME_RE = re.compile(r"\b(\d{1,2}:\d{2})(?::\d{2})?\b")

# Λέξεις-κλειδιά για να μαντέψουμε ποια στήλη είναι τα φωτοβολταϊκά (με σειρά προτεραιότητας).
PV_KEYWORDS = ["distributed", "διεσπαρμ", "photovolta", "φωτοβολτ", "pv", "solar", "ηλιακ", "res"]


def page_url(start: date, days: int = 7) -> str:
    return f"{BASE_URL}?startdt={start:%d-%m-%Y}&enddt=%2B{days}days"


def _fetch_html(url: str, use_cache: bool = True, retries: int = 4) -> str:
    path = TSOC_CACHE / (hashlib.md5(url.encode()).hexdigest() + ".html")
    if use_cache and path.exists() and path.stat().st_size > 1000:
        return path.read_text(encoding="utf-8")
    last = None
    for attempt in range(retries):
        try:
            r = requests.get(url, headers=HEADERS, timeout=60)
            if r.status_code == 200 and len(r.text) > 1000:
                if use_cache:
                    TSOC_CACHE.mkdir(parents=True, exist_ok=True)
                    path.write_text(r.text, encoding="utf-8")
                time.sleep(1.0)  # ευγένεια προς τον διακομιστή
                return r.text
            last = f"HTTP {r.status_code}"
        except requests.RequestException as e:  # pragma: no cover - εξαρτάται από δίκτυο
            last = str(e)
        time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Αποτυχία λήψης από ΔΣΜΚ: {url} ({last})")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text.replace("\xa0", " ")).strip()


def to_number(s: str) -> float:
    s = _clean(s)
    if s in {"", "-", "—", "N/A", "n/a"}:
        return np.nan
    # 1,234.5  ή  1.234,5  ή  1234,5
    if re.fullmatch(r"-?\d{1,3}(,\d{3})+(\.\d+)?", s):
        s = s.replace(",", "")
    elif re.fullmatch(r"-?\d{1,3}(\.\d{3})+(,\d+)?", s):
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    try:
        return float(s)
    except ValueError:
        return np.nan


def parse_generation_html(html: str) -> pd.DataFrame:
    """Βρίσκει τον πίνακα με χρονοσειρά και τον επιστρέφει με δείκτη χρόνου (τοπική ώρα Κύπρου).

    Ανέχεται: ημερομηνία+ώρα στην ίδια στήλη ή σε δύο στήλες, μορφές dd/mm/yyyy, dd-mm-yyyy, yyyy-mm-dd.
    """
    soup = BeautifulSoup(html, "lxml")
    best, best_score = None, 0
    for table in soup.find_all("table"):
        rows = []
        for tr in table.find_all("tr"):
            cells = [_clean(c.get_text(" ")) for c in tr.find_all(["th", "td"])]
            if cells:
                rows.append(cells)
        if len(rows) < 3:
            continue
        score = sum(1 for r in rows[1:] if _DATE_RE.search(" ".join(r[:2])) and _TIME_RE.search(" ".join(r[:2])))
        if score > best_score:
            best, best_score = rows, score
    if best is None or best_score < 2:
        # Εναλλακτικά: δεδομένα μέσα σε JavaScript γράφημα (Highcharts).
        df = _parse_chart_script(html)
        if df is not None:
            return df
        raise ValueError("Δεν βρέθηκε πίνακας χρονοσειράς στη σελίδα του ΔΣΜΚ.")

    header = best[0]
    data = [r for r in best[1:] if _DATE_RE.search(" ".join(r[:2]))]
    width = max(len(r) for r in data)
    if len(header) < width:
        header = header + [f"col_{i}" for i in range(len(header), width)]
    header = [h or f"col_{i}" for i, h in enumerate(header)]

    # Ημερομηνία και ώρα στην ίδια στήλη (1) ή σε δύο διαδοχικές στήλες (2);
    first = data[0]
    two_cols = (len(first) > 1 and not _TIME_RE.search(first[0])
                and _TIME_RE.search(first[1]) and not _DATE_RE.search(first[1]))
    n_time_cols = 2 if two_cols else 1

    stamps, num = [], []
    for r in data:
        r = r + [""] * (width - len(r))
        head = " ".join(r[:n_time_cols])
        d = _DATE_RE.search(head).group(1)
        t = _TIME_RE.search(head)
        stamps.append(f"{d} {t.group(1) if t else '00:00'}")
        num.append([to_number(v) for v in r[n_time_cols:width]])
    df = pd.DataFrame(num, columns=header[n_time_cols:width])
    # Το "24:00" σημαίνει 00:00 της επόμενης μέρας.
    plus_day = [s.endswith(" 24:00") for s in stamps]
    stamps = [s[:-5] + "00:00" if p else s for s, p in zip(stamps, plus_day)]
    idx = pd.to_datetime(stamps, dayfirst=not re.match(r"\d{4}-", stamps[0]), errors="coerce")
    idx = idx + pd.to_timedelta(np.where(plus_day, 1, 0), unit="D")
    df.index = idx
    df = df[~df.index.isna()]
    df = df.loc[:, df.notna().mean() > 0.5]
    return _localize(df)


def _parse_chart_script(html: str) -> pd.DataFrame | None:
    cat = re.search(r"categories\s*:\s*\[(.*?)\]", html, re.S)
    if not cat:
        return None
    cats = [c.strip().strip("'\"") for c in cat.group(1).split(",") if c.strip()]
    names = re.findall(r"name\s*:\s*['\"]([^'\"]+)['\"]", html)
    datas = re.findall(r"data\s*:\s*\[([^\]]*)\]", html)
    cols = {}
    for i, d in enumerate(datas):
        vals = [to_number(v) if v.strip() != "null" else np.nan for v in d.split(",") if v.strip()]
        if len(vals) == len(cats):
            cols[names[i] if i < len(names) else f"series_{i+1}"] = vals
    if not cols:
        return None
    df = pd.DataFrame(cols)
    df.index = pd.to_datetime(cats, dayfirst=True, errors="coerce")
    df = df[~df.index.isna()]
    return _localize(df)


def _localize(df: pd.DataFrame) -> pd.DataFrame:
    df = df[~df.index.duplicated(keep="first")].sort_index()
    idx = df.index.tz_localize(TZ, ambiguous="NaT", nonexistent="shift_forward")
    df.index = idx
    return df[~df.index.isna()]


def fetch_generation(start: date, end: date, use_cache: bool = True, progress=None) -> pd.DataFrame:
    """Παραγωγή συστήματος από start έως end (συμπεριλαμβανομένης), δείκτης σε ώρα Κύπρου."""
    frames, d = [], start
    total_days = (end - start).days + 1
    while d <= end:
        days = min(7, (end - d).days + 1)
        html = _fetch_html(page_url(d, days), use_cache=use_cache)
        df = parse_generation_html(html)
        lo = pd.Timestamp(d, tz=TZ)
        hi = pd.Timestamp(d + timedelta(days=days), tz=TZ)
        frames.append(df[(df.index >= lo) & (df.index < hi)])
        d += timedelta(days=days)
        if progress:
            progress(min(1.0, (d - start).days / total_days))
    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames)
    return out[~out.index.duplicated(keep="first")].sort_index()


def guess_pv_column(columns) -> str | None:
    low = {c: c.lower() for c in columns}
    for kw in PV_KEYWORDS:
        for c, l in low.items():
            if kw in l and "total" not in l and "συνολ" not in l:
                return c
    return None
