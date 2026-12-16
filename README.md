---
title: Drops φωτοβολταϊκών
emoji: ☀️
colorFrom: yellow
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
---

# Drops φωτοβολταϊκών και νέφωση – web app

Το ίδιο εργαλείο με το `hello.py` (Streamlit), χωρισμένο σε Python backend και HTML/JS UI.

## Εκτέλεση

```
pip install -r requirements.txt
python run.py
```

Άνοιξε http://localhost:8000. Για πρόσβαση από άλλες συσκευές: `python run.py --host 0.0.0.0`.
Κλειδιά API (Αυστραλία / ΗΠΑ) μπαίνουν στο UI ή ως μεταβλητές `OPENELECTRICITY_API_KEY`, `EIA_API_KEY`.

## Δομή

```
run.py                 εκκίνηση server (uvicorn)
pvdrops/
  config.py            φάκελοι cache, HTTP headers
  solar.py             θέση ήλιου, clear-sky GHI
  regions.py           χώρες / συστήματα, πηγές
  tsoc.py              ΔΣΜΚ Κύπρου (HTML scraping)
  sources.py           Energy-Charts, CAISO, Open Electricity, EIA, Okinawa, CSV
  detect.py            εύρεση drops
  weather.py           δορυφορική ακτινοβολία, ERA5, σκόνη, δορυφορικές εικόνες
  classify.py          εκτίμηση αιτίας, παλινδρόμηση
  db.py                βάση SQLite: παραγωγή, καιρός, εκτελέσεις και drops
  service.py           ροή εργασίας για το UI (ό,τι έκανε το Streamlit)
  api.py               HTTP API (Starlette) + σερβίρισμα του web/
web/
  index.html, style.css, app.js   UI (Plotly.js για γραφήματα)
data/pvdrops.sqlite    η βάση δεδομένων (δημιουργείται αυτόματα)
```

Οι δορυφορικές εικόνες δεν αποθηκεύονται στον server: ο browser τις φέρνει απευθείας από
EUMETSAT / NASA GIBS και τις κρατά στη δική του Cache Storage (έως 200 εικόνες).

## Βάση δεδομένων (data/pvdrops.sqlite)

Ό,τι κατεβαίνει αποθηκεύεται ως μετρήσεις, όχι ως ακατέργαστες απαντήσεις. Σε κάθε αίτημα
κατεβαίνουν μόνο οι μέρες που λείπουν ή που δεν είναι ακόμα οριστικές (π.χ. χθεσινή παραγωγή,
ERA5 των τελευταίων ~7 ημερών). Αυτές ξαναζητούνται το πολύ μία φορά την ώρα.

| Πίνακας | Περιεχόμενο |
|---|---|
| `regions`, `weather_points` | περιοχές και σημεία μέτρησης καιρού |
| `generation` | παραγωγή (MW) ανά περιοχή, σειρά και χρόνο UTC |
| `irradiance` | ακτινοβολία δορυφόρου ανά σημείο: `ghi`, `ghi_clear`, `k` |
| `clouds` | νέφωση ERA5 (%) ανά σημείο |
| `dust` | σκόνη (μg/m³) και AOD ανά σημείο |
| `fetch_log` | ποια μέρα κατέβηκε πότε (για κάθε είδος και περιοχή) |
| `runs` | κάθε «Βρες drops» με τις ρυθμίσεις του |
| `drops` | οι πτώσεις κάθε εκτέλεσης, με αιτία και μετρικές καιρού |
| `v_drops`, `v_generation` | όψεις με ονόματα περιοχών, για εύκολα ερωτήματα |

Οι χρόνοι `*_utc` είναι κείμενο `YYYY-MM-DD HH:MM:SS` σε UTC. Ανοίγει με το
[DB Browser for SQLite](https://sqlitebrowser.org/) ή από Python:

```python
import sqlite3, pandas as pd
con = sqlite3.connect("data/pvdrops.sqlite")
pd.read_sql("SELECT cause, COUNT(*) n, AVG(drop_pct_norm) avg_pct FROM v_drops WHERE run_id = 3 GROUP BY cause", con)
pd.read_sql("SELECT time_utc, mw FROM generation WHERE region='EU-gr' AND series='Φωτοβολταϊκά (MW)'", con)
```

Η βάση μπορεί να σβηστεί οποιαδήποτε στιγμή· ξαναφτιάχνεται και τα δεδομένα ξανακατεβαίνουν.

## API

| Μέθοδος | Διαδρομή | Σώμα / παράμετροι | Επιστρέφει |
|---|---|---|---|
| GET | `/api/regions` | – | περιοχές, ομάδες, πηγές |
| POST | `/api/csv/preview` | `{content_b64}` | στήλες CSV |
| POST | `/api/load` | `{region, start, end, api_key?, csv?}` | `dataset_id`, στήλες, προεπισκόπηση |
| POST | `/api/drops` | `{dataset_id, pv_cols, threshold, method, max_window, min_elev, top_n, weather}` | πτώσεις, πίνακας, σύνοψη |
| POST | `/api/day` | `{dataset_id, index}` | γράφημα ημέρας, χάρτες σημείων, δορυφόρος |
| GET | `/api/runs` | `limit` (προαιρ.) | αποθηκευμένες εκτελέσεις |

Τα φορτωμένα δεδομένα κρατιούνται στη μνήμη του server (έως 20)· μετά από επανεκκίνηση το UI τα ξαναφορτώνει αυτόματα.
