"""Κοινές ρυθμίσεις: φάκελοι cache και HTTP headers."""
from __future__ import annotations

from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = PROJECT_ROOT / "cache"          # μόνο αν οι συναρτήσεις κληθούν με use_cache=True
DATA_DIR = PROJECT_ROOT / "data"            # βάση SQLite (pvdrops.sqlite)
WEB_DIR = PROJECT_ROOT / "web"

HEADERS = {
    "User-Agent": ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                   "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"),
    "Accept": "text/html,application/xhtml+xml",
    "Accept-Language": "en-GB,en;q=0.9,el;q=0.8",
}
