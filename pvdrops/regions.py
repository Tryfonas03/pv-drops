"""Όλες οι χώρες και τα συστήματα που υποστηρίζονται, ομαδοποιημένα ανά ήπειρο.

Κάθε εγγραφή λέει: από πού έρχεται η φωτοβολταϊκή παραγωγή (source), σε ποια ζώνη ώρας
είναι, ποια περιοχή καλύπτει (bbox) και σε ποια σημεία ζητάμε ακτινοβολία/νέφωση/σκόνη.
Ό,τι κι αν δίνει η πηγή (λεπτά, ώρες, kW, 万kW, UTC ή τοπική ώρα), μετατρέπεται στην ίδια
μορφή με την Κύπρο: σειρά MW με δείκτη σε τοπική ώρα.

Πηγές:
  tsoc    ΔΣΜΚ Κύπρου (15 λεπτά)
  ec      Energy-Charts / Fraunhofer ISE (Ευρώπη, 15 ή 60 λεπτά, χωρίς κλειδί)
  caiso   CAISO Today's Outlook, Καλιφόρνια (5 λεπτά, χωρίς κλειδί)
  oe      Open Electricity, Αυστραλία WEM/NEM (5 λεπτά, δωρεάν κλειδί)
  eia     U.S. EIA Hourly Electric Grid Monitor, ΗΠΑ (ωριαία, δωρεάν κλειδί)
  jp      Ιαπωνικές εταιρείες δικτύου, エリア需給実績 (30 λεπτά, χωρίς κλειδί)
  csv     Δικό σου αρχείο CSV (για νησιά χωρίς δημόσια χρονοσειρά: Χαβάη, Κανάρια κ.λπ.)

Ήπειροι: η Κύπρος μπαίνει στην Ευρώπη (μέλος ΕΕ), η Χαβάη στην Ωκεανία, τα Κανάρια και η
Ρεϊνιόν στην Αφρική (γεωγραφικά).
"""
from __future__ import annotations

from dataclasses import dataclass, replace

EUROPE, ASIA, AFRICA = "Ευρώπη", "Ασία", "Αφρική"
N_AMERICA, S_AMERICA, OCEANIA = "Βόρεια Αμερική", "Νότια Αμερική", "Ωκεανία"
GROUPS = [EUROPE, ASIA, AFRICA, N_AMERICA, S_AMERICA, OCEANIA]


@dataclass(frozen=True)
class Region:
    key: str
    name: str
    group: str                                  # ήπειρος
    source: str
    code: str                                   # κωδικός στην πηγή (π.χ. "de", "WEM", "ERCO", "03")
    timezone: str
    bbox: tuple[float, float, float, float]     # (min_lat, min_lon, max_lat, max_lon)
    named_points: tuple = ()                    # ((όνομα, lat, lon), ...)· αλλιώς πλέγμα
    island: bool = False
    note: str = ""
    en: str = ""                                # αγγλικά ονόματα / λέξεις για την αναζήτηση
    name_en: str = ""                           # όνομα στα αγγλικά (για το αγγλικό UI)
    note_en: str = ""                           # σημείωση στα αγγλικά

    @property
    def center(self) -> tuple[float, float]:
        a, b, c, d = self.bbox
        return ((a + c) / 2, (b + d) / 2)

    @property
    def points(self) -> dict[str, tuple[float, float]]:
        if self.named_points:
            return {n: (la, lo) for n, la, lo in self.named_points}
        return grid_points(self.bbox, 5 if not self.island else 4)


def grid_points(bbox, n: int = 5) -> dict[str, tuple[float, float]]:
    """Ομοιόμορφο πλέγμα n×n σημείων μέσα στην περιοχή (στο εσωτερικό, όχι στις άκρες)."""
    a, b, c, d = bbox
    lats = [a + (c - a) * (i + 0.5) / n for i in range(n)]
    lons = [b + (d - b) * (j + 0.5) / n for j in range(n)]
    return {f"Σ{i + 1}{j + 1}": (round(la, 3), round(lo, 3))
            for i, la in enumerate(lats) for j, lo in enumerate(lons)}


R: list[Region] = []

# ======================================================================= Ευρώπη
# ---- Κύπρος (ΔΣΜΚ) -----------------------------------------------------
R.append(Region(
    "CY", "Κύπρος", EUROPE, "tsoc", "", "Asia/Nicosia",
    (34.30, 31.90, 35.80, 34.70), island=True,
    named_points=(("Λευκωσία", 35.17, 33.36), ("Κοκκινοτριμιθιά", 35.15, 33.20), ("Δάλι", 35.02, 33.42),
                  ("Λάρνακα", 34.92, 33.63), ("Ξυλοφάγου", 34.98, 33.85), ("Παραλίμνι", 35.04, 33.98),
                  ("Κοφίνου", 34.82, 33.39), ("Λεμεσός", 34.68, 33.04), ("Πισσούρι", 34.67, 32.70),
                  ("Πάφος", 34.77, 32.42), ("Πόλις", 35.04, 32.43), ("Τρόοδος", 34.94, 32.86)),
    note="ΔΣΜΚ: διεσπαρμένη παραγωγή (εκτίμηση), 15 λεπτά.", en="Cyprus TSOC"))

# ---- Energy-Charts -------------------------------------------------------
_EC = [
    ("gr", "Ελλάδα", "Europe/Athens", (35.0, 20.0, 41.5, 26.5), "Greece"),
    ("es", "Ισπανία (ηπειρωτική)", "Europe/Madrid", (36.0, -9.3, 43.8, 3.3), "Spain"),
    ("pt", "Πορτογαλία", "Europe/Lisbon", (36.9, -9.6, 42.2, -6.2), "Portugal"),
    ("it", "Ιταλία", "Europe/Rome", (36.6, 6.6, 47.1, 18.5), "Italy"),
    ("de", "Γερμανία", "Europe/Berlin", (47.3, 5.9, 55.1, 15.0), "Germany"),
    ("fr", "Γαλλία", "Europe/Paris", (42.3, -4.8, 51.1, 8.2), "France"),
    ("nl", "Ολλανδία", "Europe/Amsterdam", (50.8, 3.4, 53.6, 7.2), "Netherlands Holland"),
    ("be", "Βέλγιο", "Europe/Brussels", (49.5, 2.5, 51.5, 6.4), "Belgium"),
    ("lu", "Λουξεμβούργο", "Europe/Luxembourg", (49.4, 5.7, 50.2, 6.5), "Luxembourg"),
    ("at", "Αυστρία", "Europe/Vienna", (46.4, 9.5, 49.0, 17.2), "Austria"),
    ("ch", "Ελβετία", "Europe/Zurich", (45.8, 5.9, 47.8, 10.5), "Switzerland"),
    ("pl", "Πολωνία", "Europe/Warsaw", (49.0, 14.1, 54.9, 24.2), "Poland"),
    ("cz", "Τσεχία", "Europe/Prague", (48.5, 12.1, 51.1, 18.9), "Czechia Czech Republic"),
    ("sk", "Σλοβακία", "Europe/Bratislava", (47.7, 16.8, 49.6, 22.6), "Slovakia"),
    ("hu", "Ουγγαρία", "Europe/Budapest", (45.7, 16.1, 48.6, 22.9), "Hungary"),
    ("si", "Σλοβενία", "Europe/Ljubljana", (45.4, 13.4, 46.9, 16.6), "Slovenia"),
    ("hr", "Κροατία", "Europe/Zagreb", (42.4, 13.5, 46.6, 19.4), "Croatia"),
    ("ba", "Βοσνία-Ερζεγοβίνη", "Europe/Sarajevo", (42.6, 15.7, 45.3, 19.6), "Bosnia Herzegovina"),
    ("rs", "Σερβία", "Europe/Belgrade", (42.2, 18.8, 46.2, 23.0), "Serbia"),
    ("me", "Μαυροβούνιο", "Europe/Podgorica", (41.8, 18.4, 43.6, 20.4), "Montenegro"),
    ("mk", "Βόρεια Μακεδονία", "Europe/Skopje", (40.8, 20.4, 42.4, 23.0), "North Macedonia"),
    ("xk", "Κόσοβο", "Europe/Belgrade", (41.9, 20.0, 43.3, 21.8), "Kosovo"),
    ("bg", "Βουλγαρία", "Europe/Sofia", (41.2, 22.4, 44.2, 28.6), "Bulgaria"),
    ("ro", "Ρουμανία", "Europe/Bucharest", (43.6, 20.3, 48.3, 29.7), "Romania"),
    ("md", "Μολδαβία", "Europe/Chisinau", (45.5, 26.6, 48.5, 30.1), "Moldova"),
    ("ua", "Ουκρανία", "Europe/Kyiv", (44.4, 22.1, 52.4, 40.2), "Ukraine"),
    ("ge", "Γεωργία", "Asia/Tbilisi", (41.0, 40.0, 43.6, 46.7), "Georgia"),
    ("dk", "Δανία", "Europe/Copenhagen", (54.6, 8.1, 57.8, 12.7), "Denmark"),
    ("se", "Σουηδία", "Europe/Stockholm", (55.3, 11.1, 64.0, 20.0), "Sweden"),
    ("no", "Νορβηγία", "Europe/Oslo", (58.0, 5.0, 63.5, 12.0), "Norway"),
    ("fi", "Φινλανδία", "Europe/Helsinki", (59.8, 21.0, 65.0, 30.0), "Finland"),
    ("ee", "Εσθονία", "Europe/Tallinn", (57.5, 21.8, 59.7, 28.2), "Estonia"),
    ("lv", "Λετονία", "Europe/Riga", (55.7, 21.0, 58.1, 28.2), "Latvia"),
    ("lt", "Λιθουανία", "Europe/Vilnius", (53.9, 21.0, 56.5, 26.8), "Lithuania"),
    ("ie", "Ιρλανδία", "Europe/Dublin", (51.4, -10.5, 55.4, -6.0), "Ireland"),
    ("uk", "Ηνωμένο Βασίλειο", "Europe/London", (49.9, -6.0, 56.0, 1.8), "United Kingdom Great Britain UK England"),
]
for _code, _nm, _tz, _bb, _en in _EC:
    R.append(Region(f"EU-{_code}", _nm, EUROPE, "ec", _code, _tz, _bb, island=(_code == "ie"),
                    note="Energy-Charts (Fraunhofer ISE), 15 ή 60 λεπτά ανάλογα με τη χώρα.", en=_en))

# ======================================================================= Ασία (Ιαπωνία)
# Όλες οι εταιρείες δικτύου δημοσιεύουν την ίδια εθνική μορφή エリア需給実績 (μηνιαίο CSV).
R.append(Region(
    "OKI", "Ιαπωνία – Οκινάουα (Okinawa Electric)", ASIA, "jp", "10", "Asia/Tokyo",
    (26.05, 127.60, 26.90, 128.35), island=True,
    named_points=(("Νάχα", 26.21, 127.68), ("Ιτομάν", 26.12, 127.67), ("Ναντζό", 26.16, 127.77),
                  ("Γιομιτάν", 26.40, 127.74), ("Οκινάουα", 26.33, 127.80), ("Ουρούμα", 26.38, 127.86),
                  ("Νάγκο", 26.59, 127.98), ("Κουνιγκάμι", 26.75, 128.18)),
    note="Okinawa Electric エリア需給実績, 30 λεπτά (μέσος όρος kW του μισάωρου).",
    en="Japan Okinawa Naha"))
_JP = [
    ("01", "Χοκάιντο (Hokkaido Electric)", (41.4, 139.8, 45.6, 145.8), "Hokkaido Sapporo"),
    ("02", "Τοχόκου (Tohoku Electric)", (36.8, 137.6, 41.6, 142.1), "Tohoku Sendai Niigata"),
    ("03", "Τόκιο / Κάντο (TEPCO)", (34.9, 138.4, 37.2, 140.9), "Tokyo TEPCO Kanto"),
    ("05", "Χοκουρίκου (Hokuriku Electric)", (35.4, 135.4, 37.6, 137.8), "Hokuriku Toyama Kanazawa"),
    ("06", "Κανσάι (Kansai Electric)", (33.4, 134.2, 35.8, 136.5), "Kansai Osaka Kyoto Kobe"),
    ("07", "Τσουγκόκου (Chugoku Electric)", (33.7, 130.8, 35.6, 134.5), "Chugoku Hiroshima Okayama"),
    ("08", "Σικόκου (Shikoku Electric)", (32.7, 132.0, 34.6, 134.8), "Shikoku Matsuyama Takamatsu"),
    ("09", "Κιούσου (Kyushu Electric)", (30.9, 129.5, 34.0, 132.1), "Kyushu Fukuoka Kagoshima"),
]
for _code, _nm, _bb, _en in _JP:
    R.append(Region(f"JP-{_code}", f"Ιαπωνία – {_nm}", ASIA, "jp", _code, "Asia/Tokyo", _bb,
                    note="エリア需給実績 της εταιρείας δικτύου, 30 λεπτά (μέσος όρος του μισάωρου).",
                    en=f"Japan {_en}"))

# ======================================================================= Βόρεια Αμερική
R.append(Region("US-CAISO", "ΗΠΑ – Καλιφόρνια (CAISO)", N_AMERICA, "caiso", "", "America/Los_Angeles",
                (32.5, -122.5, 40.5, -114.5), note="CAISO Today's Outlook, 5 λεπτά.",
                en="USA United States California CAISO"))
for _code, _nm, _tz, _bb, _en in (
        ("ERCO", "Τέξας (ERCOT)", "America/Chicago", (26.0, -104.5, 34.5, -94.0), "Texas ERCOT"),
        ("FPL", "Φλόριντα (FPL)", "America/New_York", (25.0, -82.5, 30.5, -80.0), "Florida FPL"),
        ("PJM", "PJM (Μεσοατλαντικό)", "America/New_York", (36.5, -90.0, 42.5, -74.0), "PJM Mid-Atlantic"),
        ("MISO", "MISO (Μεσοδυτικές)", "America/Chicago", (30.0, -97.5, 48.5, -84.0), "MISO Midwest"),
        ("NYIS", "Νέα Υόρκη (NYISO)", "America/New_York", (40.5, -79.8, 45.0, -72.0), "New York NYISO"),
        ("ISNE", "Νέα Αγγλία (ISO-NE)", "America/New_York", (41.0, -73.7, 47.4, -67.0), "New England ISO-NE"),
        ("SWPP", "Southwest Power Pool", "America/Chicago", (33.0, -104.0, 48.0, -94.0), "SPP Southwest"),
        ("DUK", "Duke Energy Carolinas", "America/New_York", (34.0, -84.3, 36.6, -77.5), "Duke Carolina"),
        ("SOCO", "Southern Company", "America/New_York", (30.3, -88.5, 35.0, -81.0), "Southern Georgia Alabama"),
        ("AZPS", "Αριζόνα (APS)", "America/Phoenix", (31.3, -114.8, 37.0, -109.0), "Arizona APS"),
        ("NEVP", "Νεβάδα (NV Energy)", "America/Los_Angeles", (35.0, -120.0, 42.0, -114.0), "Nevada")):
    R.append(Region(f"US-{_code}", f"ΗΠΑ – {_nm}", N_AMERICA, "eia", _code, _tz, _bb,
                    note="EIA-930, ωριαία (μέση ισχύς της ώρας).", en=f"USA United States {_en}"))

# ======================================================================= Ωκεανία (Αυστραλία)
R.append(Region("WA", "Αυστραλία – Δυτική Αυστραλία (SWIS / WEM)", OCEANIA, "oe", "WEM",
                "Australia/Perth", (-35.2, 114.9, -30.5, 118.5), island=True,
                note="Open Electricity: utility 5 λεπτά + στέγες 30 λεπτά (παρεμβολή).",
                en="Australia Western Australia Perth WEM SWIS"))
for _code, _nm, _bb, _en in (("QLD1", "Κουίνσλαντ", (-28.5, 145.0, -16.5, 153.6), "Queensland Brisbane"),
                             ("NSW1", "Νέα Νότια Ουαλία", (-37.5, 145.5, -28.2, 153.6), "New South Wales Sydney"),
                             ("VIC1", "Βικτώρια", (-39.2, 141.0, -34.0, 150.0), "Victoria Melbourne"),
                             ("SA1", "Νότια Αυστραλία", (-38.1, 134.5, -32.0, 141.0), "South Australia Adelaide"),
                             ("TAS1", "Τασμανία", (-43.6, 144.6, -40.6, 148.5), "Tasmania Hobart")):
    R.append(Region(f"AU-{_code}", f"Αυστραλία – {_nm} (NEM)", OCEANIA, "oe", _code,
                    "Australia/Brisbane", _bb, island=(_code == "TAS1"),
                    note="Ώρα NEM = UTC+10 όλο τον χρόνο.", en=f"Australia NEM {_en}"))

# ======================================================================= Νησιά με δικό σου CSV
_CSV = [
    ("HI", "Χαβάη – Οάχου (δικό σου CSV)", OCEANIA, "Pacific/Honolulu", (21.25, -158.30, 21.72, -157.65),
     (("Χονολουλού", 21.31, -157.86), ("Καπολέι", 21.34, -158.08), ("Ουαχιάουα", 21.50, -158.02),
      ("Κανεόχε", 21.40, -157.80), ("Χαλέιβα", 21.59, -158.10), ("Ουαϊάναε", 21.44, -158.18)),
     "Hawaii Oahu Honolulu USA"),
    ("GC", "Κανάρια – Γκραν Κανάρια (δικό σου CSV)", AFRICA, "Atlantic/Canary", (27.73, -15.85, 28.18, -15.35), (),
     "Canary Islands Gran Canaria Spain"),
    ("TF", "Κανάρια – Τενερίφη (δικό σου CSV)", AFRICA, "Atlantic/Canary", (27.99, -16.93, 28.60, -16.10), (),
     "Canary Islands Tenerife Spain"),
    ("RE", "Ρεϊνιόν (δικό σου CSV)", AFRICA, "Indian/Reunion", (-21.40, 55.20, -20.85, 55.85), (),
     "Reunion France"),
    ("PR", "Πουέρτο Ρίκο (δικό σου CSV)", N_AMERICA, "America/Puerto_Rico", (17.90, -67.30, 18.50, -65.60), (),
     "Puerto Rico USA"),
    ("MT", "Μάλτα (δικό σου CSV)", EUROPE, "Europe/Malta", (35.80, 14.18, 36.08, 14.58), (), "Malta"),
    ("CR", "Κρήτη (δικό σου CSV)", EUROPE, "Europe/Athens", (34.90, 23.50, 35.70, 26.30), (), "Crete Greece"),
    ("ML", "Μαγιόρκα (δικό σου CSV)", EUROPE, "Europe/Madrid", (39.25, 2.30, 39.97, 3.48), (),
     "Mallorca Majorca Spain Balearic"),
]
for _code, _nm, _grp, _tz, _bb, _pts, _en in _CSV:
    R.append(Region(f"CSV-{_code}", _nm, _grp, "csv", _code, _tz, _bb,
                    named_points=_pts, island=True,
                    note="Δεν υπάρχει δημόσια χρονοσειρά· ανέβασε CSV (χρόνος + MW).", en=_en))

# ======================================================================= αγγλικά (UI στα αγγλικά)
NAME_EN = {
    "CY": "Cyprus",
    "OKI": "Japan – Okinawa (Okinawa Electric)",
    "JP-01": "Japan – Hokkaido (Hokkaido Electric)", "JP-02": "Japan – Tohoku (Tohoku Electric)",
    "JP-03": "Japan – Tokyo / Kanto (TEPCO)", "JP-05": "Japan – Hokuriku (Hokuriku Electric)",
    "JP-06": "Japan – Kansai (Kansai Electric)", "JP-07": "Japan – Chugoku (Chugoku Electric)",
    "JP-08": "Japan – Shikoku (Shikoku Electric)", "JP-09": "Japan – Kyushu (Kyushu Electric)",
    "US-CAISO": "USA – California (CAISO)", "US-ERCO": "USA – Texas (ERCOT)", "US-FPL": "USA – Florida (FPL)",
    "US-PJM": "USA – PJM (Mid-Atlantic)", "US-MISO": "USA – MISO (Midwest)", "US-NYIS": "USA – New York (NYISO)",
    "US-ISNE": "USA – New England (ISO-NE)", "US-SWPP": "USA – Southwest Power Pool",
    "US-DUK": "USA – Duke Energy Carolinas", "US-SOCO": "USA – Southern Company",
    "US-AZPS": "USA – Arizona (APS)", "US-NEVP": "USA – Nevada (NV Energy)",
    "WA": "Australia – Western Australia (SWIS / WEM)", "AU-QLD1": "Australia – Queensland (NEM)",
    "AU-NSW1": "Australia – New South Wales (NEM)", "AU-VIC1": "Australia – Victoria (NEM)",
    "AU-SA1": "Australia – South Australia (NEM)", "AU-TAS1": "Australia – Tasmania (NEM)",
    "EU-gr": "Greece", "EU-es": "Spain (mainland)", "EU-pt": "Portugal", "EU-it": "Italy", "EU-de": "Germany",
    "EU-fr": "France", "EU-nl": "Netherlands", "EU-be": "Belgium", "EU-lu": "Luxembourg", "EU-at": "Austria",
    "EU-ch": "Switzerland", "EU-pl": "Poland", "EU-cz": "Czechia", "EU-sk": "Slovakia", "EU-hu": "Hungary",
    "EU-si": "Slovenia", "EU-hr": "Croatia", "EU-ba": "Bosnia and Herzegovina", "EU-rs": "Serbia",
    "EU-me": "Montenegro", "EU-mk": "North Macedonia", "EU-xk": "Kosovo", "EU-bg": "Bulgaria",
    "EU-ro": "Romania", "EU-md": "Moldova", "EU-ua": "Ukraine", "EU-ge": "Georgia", "EU-dk": "Denmark",
    "EU-se": "Sweden", "EU-no": "Norway", "EU-fi": "Finland", "EU-ee": "Estonia", "EU-lv": "Latvia",
    "EU-lt": "Lithuania", "EU-ie": "Ireland", "EU-uk": "United Kingdom",
    "CSV-HI": "Hawaii – Oahu (your CSV)", "CSV-GC": "Canary Islands – Gran Canaria (your CSV)",
    "CSV-TF": "Canary Islands – Tenerife (your CSV)", "CSV-RE": "Réunion (your CSV)",
    "CSV-PR": "Puerto Rico (your CSV)", "CSV-MT": "Malta (your CSV)", "CSV-CR": "Crete (your CSV)",
    "CSV-ML": "Mallorca (your CSV)",
}
NOTE_EN_BY_SOURCE = {
    "tsoc": "TSOC: distributed generation (estimate), 15 min.",
    "ec": "Energy-Charts (Fraunhofer ISE), 15 or 60 min depending on the country.",
    "jp": "Grid company area supply–demand data (エリア需給実績), 30 min (half-hour average).",
    "caiso": "CAISO Today's Outlook, 5 min.",
    "eia": "EIA-930, hourly (average power over the hour).",
    "oe": "NEM time = UTC+10 all year.",
    "csv": "No public time series; upload a CSV (time + MW).",
}
NOTE_EN_BY_KEY = {
    "OKI": "Okinawa Electric area supply–demand data (エリア需給実績), 30 min (half-hour average).",
    "WA": "Open Electricity: utility 5 min + rooftop 30 min (interpolated).",
}
R = [replace(r, name_en=NAME_EN.get(r.key, r.name),
             note_en=NOTE_EN_BY_KEY.get(r.key, NOTE_EN_BY_SOURCE.get(r.source, r.note))) for r in R]

REGIONS: dict[str, Region] = {r.key: r for r in R}

SOURCE_INFO = {
    "tsoc": "ΔΣΜΚ – Archive total daily system generation (15 λεπτά, τοπική ώρα)",
    "ec": "Energy-Charts API (Fraunhofer ISE, CC BY 4.0) – public_power, Solar",
    "caiso": "CAISO Today's Outlook – fuelsource.csv (5 λεπτά, ώρα Ειρηνικού)",
    "oe": "Open Electricity API v4 (AEMO) – power, solar_utility + solar_rooftop",
    "eia": "U.S. EIA API v2 – electricity/rto/fuel-type-data, SUN (ωριαία, UTC)",
    "jp": "Ιαπωνική εταιρεία δικτύου – エリア需給実績 CSV, 太陽光 (30 λεπτά, ώρα Ιαπωνίας)",
    "csv": "Αρχείο CSV του χρήστη",
}
SOURCE_INFO_EN = {
    "tsoc": "TSOC – Archive of total daily system generation (15 min, local time)",
    "ec": "Energy-Charts API (Fraunhofer ISE, CC BY 4.0) – public_power, Solar",
    "caiso": "CAISO Today's Outlook – fuelsource.csv (5 min, Pacific time)",
    "oe": "Open Electricity API v4 (AEMO) – power, solar_utility + solar_rooftop",
    "eia": "U.S. EIA API v2 – electricity/rto/fuel-type-data, SUN (hourly, UTC)",
    "jp": "Japanese grid company – エリア需給実績 CSV, 太陽光 (30 min, Japan time)",
    "csv": "User CSV file",
}
NEEDS_KEY = {"oe": ("OPENELECTRICITY_API_KEY", "https://platform.openelectricity.org.au"),
             "eia": ("EIA_API_KEY", "https://www.eia.gov/opendata/register.php")}


def expand_bbox(bbox, frac: float = 0.15) -> tuple[float, float, float, float]:
    """Μεγαλώνει λίγο την περιοχή (για τις δορυφορικές εικόνες)."""
    a, b, c, d = bbox
    dy, dx = (c - a) * frac, (d - b) * frac
    return (a - dy, b - dx, c + dy, d + dx)
