"""Μηνύματα του server σε ελληνικά και αγγλικά.

Η γλώσσα κάθε αιτήματος ορίζεται από το api.py (κεφαλίδα X-Lang) στη μεταβλητή LANG,
οπότε οι συναρτήσεις καλούν απλά tr("κλειδί", ...) χωρίς να περνούν τη γλώσσα παντού.
Τα υπόλοιπα κείμενα του UI μεταφράζονται στον browser (web/app.js).
"""
from __future__ import annotations

from contextvars import ContextVar

LANGS = ("el", "en")
LANG: ContextVar[str] = ContextVar("lang", default="el")

MESSAGES: dict[str, dict[str, str]] = {
    "expected_json": {"el": "Αναμενόταν JSON αντικείμενο.", "en": "Expected a JSON object."},
    "unknown_region": {"el": "Άγνωστη περιοχή: {key}", "en": "Unknown region: {key}"},
    "bad_date": {"el": "Μη έγκυρη ημερομηνία: {value}", "en": "Invalid date: {value}"},
    "end_before_start": {"el": "Η ημερομηνία τέλους είναι πριν την αρχή.",
                         "en": "The end date is before the start date."},
    "csv_unreadable": {"el": "Δεν διαβάστηκε το CSV: {err}", "en": "Could not read the CSV: {err}"},
    "csv_required": {"el": "Ανέβασε CSV (στήλη χρόνου + στήλη MW ή kW) και διάλεξε τις στήλες.",
                     "en": "Upload a CSV (a time column + an MW or kW column) and choose the columns."},
    "dataset_missing": {"el": "Τα δεδομένα δεν υπάρχουν πια στον server. Πάτα ξανά «Βρες drops».",
                        "en": "The data is no longer on the server. Click “Find drops” again."},
    "download_failed": {"el": "Δεν κατέβηκαν δεδομένα ({source}): {details}",
                        "en": "Could not download data ({source}): {details}"},
    "tsoc_try_page": {"el": " — Δοκίμασε να ανοίξεις τη σελίδα: {url}", "en": " — Try opening the page: {url}"},
    "not_refreshed": {"el": "Δεν ανανεώθηκαν οι μέρες {days} (χρησιμοποιούνται όσα υπάρχουν στη βάση).",
                      "en": "Days {days} could not be refreshed (using what is already in the database)."},
    "no_data": {"el": "Η πηγή δεν επέστρεψε δεδομένα για αυτές τις ημερομηνίες.",
                "en": "The source returned no data for these dates."},
    "choose_pv": {"el": "Διάλεξε τη στήλη των φωτοβολταϊκών.", "en": "Choose the solar PV column."},
    "bad_method": {"el": "Η μέθοδος πρέπει να είναι normalized ή raw.",
                   "en": "The method must be normalized or raw."},
    "no_detection": {"el": "Δεν έχει γίνει ακόμα εύρεση drops.", "en": "No drop detection has been run yet."},
    "bad_drop": {"el": "Μη έγκυρη πτώση.", "en": "Invalid drop."},
    "key_required_oe": {"el": "Χρειάζεται δωρεάν κλειδί Open Electricity (platform.openelectricity.org.au).",
                        "en": "A free Open Electricity API key is required (platform.openelectricity.org.au)."},
    "key_required_eia": {"el": "Χρειάζεται δωρεάν κλειδί EIA (eia.gov/opendata/register.php).",
                         "en": "A free EIA API key is required (eia.gov/opendata/register.php)."},
    "caiso_no_files": {"el": "Το CAISO δεν έδωσε αρχεία για αυτές τις μέρες (π.χ. {url}).",
                       "en": "CAISO returned no files for these days (e.g. {url})."},
    "csv_region": {"el": "Για αυτή την περιοχή ανέβασε δικό σου αρχείο CSV.",
                   "en": "For this region, upload your own CSV file."},
    "server_error": {"el": "Σφάλμα στον server: {err}", "en": "Server error: {err}"},
}


def norm_lang(value: str | None) -> str:
    v = (value or "").strip().lower()[:2]
    return v if v in LANGS else "el"


def tr(msg_id: str, lang: str | None = None, /, **kw) -> str:
    """Μήνυμα στη γλώσσα του τρέχοντος αιτήματος (ή στη lang, αν δοθεί)."""
    m = MESSAGES[msg_id]
    return m.get(lang or LANG.get(), m["el"]).format(**kw)
