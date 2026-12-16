/* Web UI για το Drops φωτοβολταϊκών. Μιλά με το Python API (/api/...). */
"use strict";

const $ = (sel) => document.querySelector(sel);

const state = {
  catalog: null,
  regions: {},          // key → region
  csv: null,            // {content_b64, columns}
  dataset: null,        // απάντηση /api/load
  datasetKey: null,     // ποιες ρυθμίσεις φόρτωσαν το dataset
  pvCols: [],
  result: null,         // απάντηση /api/drops
  day: null,            // απάντηση /api/day
  layer: null,
  busy: false,
  status: null,         // {kind, key, params}: μεταφράσιμο μήνυμα κατάστασης
  objectUrls: [],       // blob: URLs των εικόνων που εμφανίζονται (ελευθερώνονται στην αλλαγή)
};

// ------------------------------------------------------------------ γλώσσα (ελληνικά / αγγλικά)
const I18N = {
  el: {
    page_title: "Drops φωτοβολταϊκών",
    title: "Drops φωτοβολταϊκής παραγωγής και νέφωση",
    language: "Γλώσσα",
    theme_to_dark: "Σκούρο θέμα",
    theme_to_light: "Φωτεινό θέμα",
    settings: "Ρυθμίσεις",
    world_region: "Περιοχή του κόσμου",
    country: "Χώρα / σύστημα",
    search_ph: "Αναζήτηση… (π.χ. Ελλάδα, Germany, Tokyo)",
    free_signup: "Δωρεάν εγγραφή:",
    csv_file: "Αρχείο CSV με χρόνο και MW",
    time_col: "Στήλη χρόνου",
    pv_cols_csv: "Στήλη(-ες) Φ/Β",
    times_utc: "Οι χρόνοι είναι σε UTC",
    unit: "Μονάδα",
    from: "Από",
    to: "Έως",
    min_drop: "Ελάχιστη πτώση (%)",
    method: "Μέθοδος μέτρησης",
    method_norm: "Διορθωμένη για τον ήλιο (προτείνεται)",
    method_raw: "Ακατέργαστη: (αρχή−ελάχιστο)/αρχή",
    max_window: "Μέγιστη διάρκεια πτώσης (ώρες)",
    min_elev: "Ελάχιστο ύψος ηλίου (°)",
    min_elev_tip: "Αγνοεί πρωί/βράδυ, όπου η παραγωγή είναι μικρή.",
    top_n: "Πόσες πτώσεις να δείξει (οι μεγαλύτερες)",
    weather: "Ανάλυση καιρού για όλες τις πτώσεις",
    weather_tip: "Κατεβάζει ακτινοβολία δορυφόρου, νέφωση ERA5 και σκόνη για κάθε μέρα με πτώση.",
    run: "Βρες drops",
    dataset_summary: "Δεδομένα πηγής και επιλογή σειράς φωτοβολταϊκών",
    pv_series: "Σειρά(-ές) που αντιστοιχούν στα φωτοβολταϊκά (αθροίζονται)",
    tsoc_note: "Η διεσπαρμένη παραγωγή του ΔΣΜΚ είναι <b>εκτίμηση</b> (τα οικιακά δεν μετρούνται).",
    tab_list: "Λίστα πτώσεων",
    tab_day: "Ανάλυση ημέρας",
    tab_math: "Σύνοψη και εξίσωση",
    download: "Κατέβασε τον πίνακα (CSV)",
    choose_drop: "Διάλεξε πτώση",
    maps_caption: "Κάθε κουκκίδα είναι σημείο όπου μετρήθηκε η ακτινοβολία από δορυφόρο: " +
      "πράσινο = καθαρός ουρανός (k≈1), κόκκινο = σύννεφο (k&lt;0.6).",
    all_metrics: "Όλες οι μετρικές της πτώσης",

    server_down: "Δεν απαντά ο server: {err}",
    no_data_yet: "{g} – χωρίς δεδομένα ακόμα",
    results_all: "{n} αποτελέσματα σε όλες τις ηπείρους",
    no_country: "Δεν βρέθηκε καμία χώρα",
    api_key: "Κλειδί API ({env})",
    key_from_env: "από μεταβλητή περιβάλλοντος του server",
    sources: "Πηγές:",
    src_irr: "Ακτινοβολία: Open-Meteo Satellite Radiation API (EUMETSAT MTG/MSG, JMA Himawari, NOAA GOES)",
    src_cloud: "Νέφωση: Open-Meteo Historical (ERA5, ωριαία)",
    src_dust: "Σκόνη: Open-Meteo Air Quality (CAMS, ωριαία)",
    src_image: "Εικόνα: {name}",
    intro: "Διάλεξε περιοχή, ημερομηνίες και όριο και πάτα «Βρες drops».",
    pick_region: "Διάλεξε χώρα / σύστημα από τη λίστα.",
    pick_dates: "Διάλεξε ημερομηνία αρχής και τέλους.",
    need_csv: "Ανέβασε CSV (στήλη χρόνου + στήλη MW ή kW) και διάλεξε τις στήλες στην πλαϊνή μπάρα.",
    loading_gen: "Λήψη παραγωγής: {src}…",
    pick_pv: "Διάλεξε τη στήλη των φωτοβολταϊκών.",
    finding_weather: "Εύρεση drops και λήψη καιρικών δεδομένων…",
    finding: "Εύρεση drops…",
    dataset_caption: "Πηγή: {src}. Όλοι οι χρόνοι σε τοπική ώρα ({tz}). {n} γραμμές.",
    result_title: "{name}: βρέθηκαν {n} πτώσεις ≥ {th}% ({d0} – {d1})",
    result_caption: "Ανάλυση δεδομένων: {res} λεπτά · μέγιστη παραγωγή περιόδου {max} MW · " +
      "αγνοούνται πτώσεις που ξεκινούν κάτω από {min} MW. Αποθηκεύτηκε στη βάση ως εκτέλεση #{run}.",
    hourly_warning: "Τα δεδομένα είναι ωριαία: σύντομες πτώσεις από μεμονωμένα σύννεφα «σβήνουν» στον μέσο όρο της ώρας. " +
      "Οι πτώσεις που βρίσκονται είναι κυρίως μεγάλης διάρκειας (μέτωπα, καθολική νέφωση, περικοπές).",
    weather_missing: "Λείπουν κάποια καιρικά δεδομένα για {n} μέρα(-ες) (π.χ. το ERA5 έχει ~5 μέρες καθυστέρηση). " +
      "Λεπτομέρειες στην «Ανάλυση ημέρας».",
    no_drops: "Καμία πτώση πάνω από το όριο. Δοκίμασε μικρότερο ποσοστό ή άλλες ημερομηνίες.",
    loading_day: "Φόρτωση ανάλυσης ημέρας…",
    m_drop: "Πτώση",
    m_norm: "Διορθωμένη για τον ήλιο",
    m_time: "Χρόνος έως ελάχιστο",
    m_minutes: "{n} λεπτά",
    m_rate: "{n} MW/λεπτό",
    m_irr: "Πτώση ακτινοβολίας (δορυφόρος)",
    m_cause: "Εκτίμηση αιτίας",
    day_caption: "Τοπική ώρα {s}–{m} ({tz}, UTC{off}) = UTC {su}–{mu}. " +
      "Ο δορυφόρος και τα καιρικά δεδομένα είναι σε UTC· εδώ όλα έχουν ευθυγραμμιστεί.",
    tr_pv: "Φωτοβολταϊκά (MW)",
    tr_k: "Δείκτης καθαρού ουρανού k (μέσος)",
    tr_clear: "Ποσοστό σημείων χωρίς σύννεφο",
    ax_local: "τοπική ώρα ({tz}) – {date}",
    ax_k: "k (1 = καθαρός ουρανός)",
    ann_drop: "πτώση",
    map_before: "Λίγο πριν την πτώση",
    map_min: "Στο ελάχιστο",
    map_title: "{title}: {local} τοπική / {utc} UTC",
    mom_start: "Αρχή πτώσης",
    mom_min: "Ελάχιστο",
    mom_recovery: "Ανάκαμψη",
    mom_caption: "{title}: {local} τοπική = {utc} UTC",
    sat_title: "Δορυφορική εικόνα ({name}, ανά {step} λεπτά)",
    sat_caption: "Πηγή εικόνας: {name}. Αρχείο: {archive}",
    loading_img: "Φόρτωση εικόνας…",
    open_img: "Άνοιγμα εικόνας",
    no_img: "{caption}: δεν υπάρχει εικόνα για αυτή τη στιγμή.",
    gibs_info: "Το NASA GIBS κρατά τις εικόνες GOES/Himawari μόνο για τις τελευταίες εβδομάδες. " +
      "Για παλαιότερες μέρες άνοιξε το αρχείο RAMMB/CIRA SLIDER: {archive} (διάλεξε {scan} UTC). " +
      "Η ανάλυση με αριθμούς πιο πάνω δουλεύει κανονικά.",
    err_sat: "Ακτινοβολία δορυφόρου",
    err_era5: "Νέφωση ERA5",
    err_dust: "Σκόνη CAMS",
    math_need_weather: "Ενεργοποίησε «Ανάλυση καιρού για όλες τις πτώσεις» για τη σύνοψη.",
    math_title: "Σχέση πτώσης παραγωγής και πτώσης ακτινοβολίας από δορυφόρο",
    math_caption: "Αν η πτώση των φωτοβολταϊκών οφείλεται στα σύννεφα, τα σημεία πρέπει να είναι κοντά " +
      "στη διαγώνιο y = x. Σημεία ψηλά αριστερά (μεγάλη πτώση Φ/Β, μικρή πτώση ακτινοβολίας) " +
      "δείχνουν αιτία που δεν είναι ο καιρός.",
    hover_irr: "ακτινοβολία",
    hover_pv: "Φ/Β",
    ax_irr_drop: "Πτώση ακτινοβολίας δορυφόρου (%)",
    ax_pv_drop: "Πτώση φωτοβολταϊκών (%)",
    by_cause: "Πτώσεις ανά αιτία",
    count: "Πλήθος",
  },
  en: {
    page_title: "Solar PV drops",
    title: "Solar PV production drops and cloud cover",
    language: "Language",
    theme_to_dark: "Dark theme",
    theme_to_light: "Light theme",
    settings: "Settings",
    world_region: "World region",
    country: "Country / grid",
    search_ph: "Search… (e.g. Greece, Germany, Tokyo)",
    free_signup: "Free sign-up:",
    csv_file: "CSV file with time and MW",
    time_col: "Time column",
    pv_cols_csv: "Solar PV column(s)",
    times_utc: "Times are in UTC",
    unit: "Unit",
    from: "From",
    to: "To",
    min_drop: "Minimum drop (%)",
    method: "Measurement method",
    method_norm: "Sun-corrected (recommended)",
    method_raw: "Raw: (start−minimum)/start",
    max_window: "Maximum drop duration (hours)",
    min_elev: "Minimum sun elevation (°)",
    min_elev_tip: "Ignores morning/evening, when production is low.",
    top_n: "How many drops to show (the largest)",
    weather: "Weather analysis for all drops",
    weather_tip: "Downloads satellite irradiance, ERA5 cloud cover and dust for every day with a drop.",
    run: "Find drops",
    dataset_summary: "Source data and choice of the solar PV series",
    pv_series: "Series that correspond to solar PV (summed)",
    tsoc_note: "TSOC distributed generation is an <b>estimate</b> (rooftop systems are not metered).",
    tab_list: "List of drops",
    tab_day: "Day analysis",
    tab_math: "Summary and equation",
    download: "Download the table (CSV)",
    choose_drop: "Choose a drop",
    maps_caption: "Each dot is a point where satellite irradiance was measured: " +
      "green = clear sky (k≈1), red = cloud (k&lt;0.6).",
    all_metrics: "All metrics of the drop",

    server_down: "The server is not responding: {err}",
    no_data_yet: "{g} – no data yet",
    results_all: "{n} results across all continents",
    no_country: "No country found",
    api_key: "API key ({env})",
    key_from_env: "from the server's environment variable",
    sources: "Sources:",
    src_irr: "Irradiance: Open-Meteo Satellite Radiation API (EUMETSAT MTG/MSG, JMA Himawari, NOAA GOES)",
    src_cloud: "Cloud cover: Open-Meteo Historical (ERA5, hourly)",
    src_dust: "Dust: Open-Meteo Air Quality (CAMS, hourly)",
    src_image: "Image: {name}",
    intro: "Choose a region, dates and threshold, then press “Find drops”.",
    pick_region: "Choose a country / grid from the list.",
    pick_dates: "Choose a start and end date.",
    need_csv: "Upload a CSV (time column + MW or kW column) and choose the columns in the sidebar.",
    loading_gen: "Downloading generation: {src}…",
    pick_pv: "Choose the solar PV column.",
    finding_weather: "Finding drops and downloading weather data…",
    finding: "Finding drops…",
    dataset_caption: "Source: {src}. All times in local time ({tz}). {n} rows.",
    result_title: "{name}: found {n} drops ≥ {th}% ({d0} – {d1})",
    result_caption: "Data resolution: {res} minutes · period peak production {max} MW · " +
      "drops starting below {min} MW are ignored. Saved in the database as run #{run}.",
    hourly_warning: "The data is hourly: short drops from single clouds are averaged out over the hour. " +
      "The drops found are mostly long ones (fronts, widespread cloud, curtailment).",
    weather_missing: "Some weather data is missing for {n} day(s) (e.g. ERA5 lags by ~5 days). " +
      "Details in “Day analysis”.",
    no_drops: "No drop above the threshold. Try a lower percentage or other dates.",
    loading_day: "Loading day analysis…",
    m_drop: "Drop",
    m_norm: "Sun-corrected",
    m_time: "Time to minimum",
    m_minutes: "{n} min",
    m_rate: "{n} MW/min",
    m_irr: "Irradiance drop (satellite)",
    m_cause: "Estimated cause",
    day_caption: "Local time {s}–{m} ({tz}, UTC{off}) = UTC {su}–{mu}. " +
      "Satellite and weather data are in UTC; everything here has been aligned.",
    tr_pv: "Solar PV (MW)",
    tr_k: "Clear-sky index k (mean)",
    tr_clear: "Share of cloud-free points",
    ax_local: "local time ({tz}) – {date}",
    ax_k: "k (1 = clear sky)",
    ann_drop: "drop",
    map_before: "Just before the drop",
    map_min: "At the minimum",
    map_title: "{title}: {local} local / {utc} UTC",
    mom_start: "Drop start",
    mom_min: "Minimum",
    mom_recovery: "Recovery",
    mom_caption: "{title}: {local} local = {utc} UTC",
    sat_title: "Satellite image ({name}, every {step} minutes)",
    sat_caption: "Image source: {name}. Archive: {archive}",
    loading_img: "Loading image…",
    open_img: "Open image",
    no_img: "{caption}: no image for this moment.",
    gibs_info: "NASA GIBS keeps GOES/Himawari images only for the last few weeks. " +
      "For older days open the RAMMB/CIRA SLIDER archive: {archive} (choose {scan} UTC). " +
      "The numerical analysis above works normally.",
    err_sat: "Satellite irradiance",
    err_era5: "ERA5 cloud cover",
    err_dust: "CAMS dust",
    math_need_weather: "Enable “Weather analysis for all drops” to see the summary.",
    math_title: "Relation between production drop and satellite irradiance drop",
    math_caption: "If the solar PV drop is caused by clouds, the points should lie close to " +
      "the diagonal y = x. Points at the top left (large PV drop, small irradiance drop) " +
      "point to a cause that is not the weather.",
    hover_irr: "irradiance",
    hover_pv: "PV",
    ax_irr_drop: "Satellite irradiance drop (%)",
    ax_pv_drop: "Solar PV drop (%)",
    by_cause: "Drops by cause",
    count: "Count",
  },
};

// Κείμενα που έρχονται από τον server στα ελληνικά (στήλες, αιτίες, ήπειροι) → αγγλικά.
const EN_TERMS = {
  // ήπειροι
  "Ευρώπη": "Europe", "Ασία": "Asia", "Αφρική": "Africa", "Βόρεια Αμερική": "North America",
  "Νότια Αμερική": "South America", "Ωκεανία": "Oceania",
  // στήλες πίνακα πτώσεων
  "Ημερομηνία": "Date", "Από (τοπική ώρα)": "From (local time)", "Έως ελάχιστο": "To minimum",
  "Από (UTC)": "From (UTC)", "Έως (UTC)": "To (UTC)", "MW αρχή": "MW start", "MW ελάχιστο": "MW minimum",
  "Πτώση MW": "Drop MW", "% Μεταβολή": "% Change", "% (διορθ. για τον ήλιο)": "% (sun-corrected)",
  "Λεπτά έως ελάχιστο": "Minutes to minimum", "Διάρκεια έως 50% ανάκαμψη (λεπτά)": "Duration to 50% recovery (min)",
  "Ρυθμός (MW/λεπτό)": "Rate (MW/min)", "Αιτία": "Cause", "Τύπος": "Type",
  "Πτώση ακτινοβολίας δορυφόρου (%)": "Satellite irradiance drop (%)", "Σημεία με σύννεφο": "Cloudy points",
  "Νέφωση ERA5 (%)": "ERA5 cloud cover (%)", "Σκόνη max (μg/m³)": "Dust max (µg/m³)", "Χρόνος": "Time",
  // αιτίες
  "Σύννεφα": "Clouds", "Σύννεφα + σκόνη": "Clouds + dust", "Σκόνη": "Dust", "Άγνωστο": "Unknown",
  "Άλλο (όχι καιρός)": "Other (not weather)",
  "καθολική νέφωση (overcast)": "widespread cloud (overcast)", "διάσπαρτα σύννεφα": "scattered clouds",
  "αυξημένη σκόνη χωρίς σημαντική νέφωση": "elevated dust without significant cloud",
  "δεν βρέθηκαν καιρικά δεδομένα": "no weather data found",
  "καθαρός ουρανός: πιθανή εντολή περικοπής του διαχειριστή, απώλεια σήματος/μέτρησης ή βλάβη":
    "clear sky: possible curtailment order by the operator, signal/measurement loss or fault",
  // σειρές παραγωγής (μόνο εμφάνιση· στον server στέλνονται τα αρχικά ονόματα)
  "Φωτοβολταϊκά (MW)": "Solar PV (MW)", "Ζήτηση (MW)": "Load (MW)",
  "Μεγάλα πάρκα (MW)": "Utility-scale (MW)", "Στέγες (MW)": "Rooftop (MW)",
};

const SATELLITE_NAMES = {
  mtg: ["Meteosat MTG (EUMETSAT)", "Meteosat MTG (EUMETSAT)"],
  himawari: ["Himawari-9 (JMA) μέσω NASA GIBS", "Himawari-9 (JMA) via NASA GIBS"],
  "goes-east": ["GOES-19 East (NOAA) μέσω NASA GIBS", "GOES-19 East (NOAA) via NASA GIBS"],
  "goes-west": ["GOES-18 West (NOAA) μέσω NASA GIBS", "GOES-18 West (NOAA) via NASA GIBS"],
};

function layerLabel(id) {
  const L = {
    rgb_truecolour: ["Φυσικό χρώμα", "True colour"],
    rgb_dust: ["Σκόνη (ματζέντα = σκόνη)", "Dust (magenta = dust)"],
    rgb_cloudtype: ["Τύπος νεφών", "Cloud type"],
    rgb_geocolour: ["GeoColour", "GeoColour"],
  }[id] || (/Band3_/.test(id) ? ["Ορατό (κόκκινο κανάλι)", "Visible (red band)"]
    : /Band13_/.test(id) ? ["Υπέρυθρο", "Infrared"]
    : /GeoColor/.test(id) ? ["GeoColor", "GeoColor"] : [id, id]);
  return L[lang === "en" ? 1 : 0];
}

let lang = document.documentElement.lang === "en" ? "en" : "el";

function t(key, params = {}) {
  const s = I18N[lang][key] ?? I18N.el[key] ?? key;
  return s.replace(/\{(\w+)\}/g, (_, k) => (params[k] ?? ""));
}

// Ελληνικό κείμενο από τον server → τρέχουσα γλώσσα (αν είναι γνωστό).
function term(s) {
  return lang === "en" && typeof s === "string" && EN_TERMS[s] ? EN_TERMS[s] : s;
}

const regionName = (r) => (lang === "en" && r.name_en ? r.name_en : r.name);
const regionNote = (r) => (lang === "en" && r.note_en != null ? r.note_en : r.note);
const regionSource = (r) => (lang === "en" && r.source_info_en ? r.source_info_en : r.source_info);
const satName = (key) => (SATELLITE_NAMES[key] || [key, key])[lang === "en" ? 1 : 0];

function applyStaticText() {
  document.documentElement.lang = lang;
  document.title = t("page_title");
  for (const n of document.querySelectorAll("[data-i18n]")) n.textContent = t(n.dataset.i18n);
  for (const n of document.querySelectorAll("[data-i18n-html]")) n.innerHTML = t(n.dataset.i18nHtml);
  for (const n of document.querySelectorAll("[data-i18n-placeholder]")) n.placeholder = t(n.dataset.i18nPlaceholder);
  for (const n of document.querySelectorAll("[data-i18n-title]")) n.title = t(n.dataset.i18nTitle);
  for (const n of document.querySelectorAll("[data-i18n-aria]")) n.setAttribute("aria-label", t(n.dataset.i18nAria));
  $("#lang").value = lang;
  updateThemeButton();
}

function setLang(next) {
  if (next === lang) return;
  lang = next;
  try { localStorage.setItem("pvdrops-lang", lang); } catch { /* ιδιωτική περιήγηση */ }
  applyStaticText();
  rerenderAll();
}

// ------------------------------------------------------------------ θέμα (φωτεινό / σκούρο)
const theme = () => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

function updateThemeButton() {
  const b = $("#theme-toggle");
  const dark = theme() === "dark";
  b.textContent = dark ? "☀" : "☾";
  b.title = t(dark ? "theme_to_light" : "theme_to_dark");
  b.setAttribute("aria-label", b.title);
}

function setTheme(next) {
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("pvdrops-theme", next); } catch { /* ιδιωτική περιήγηση */ }
  updateThemeButton();
  // Τα γραφήματα Plotly δεν διαβάζουν CSS: ξαναχρωματίζονται.
  for (const c of document.querySelectorAll(".js-plotly-plot")) {
    Plotly.relayout(c, plotColors());
  }
}

function plotColors() {
  const dark = theme() === "dark";
  const text = dark ? "#e6e8ee" : "#1f2430";
  const grid = dark ? "#2e333d" : "#e5e7eb";
  return {
    paper_bgcolor: dark ? "#14161c" : "#ffffff",
    plot_bgcolor: dark ? "#14161c" : "#ffffff",
    "font.color": text,
    "xaxis.gridcolor": grid, "yaxis.gridcolor": grid,
    "xaxis.zerolinecolor": grid, "yaxis.zerolinecolor": grid,
  };
}

// Χρώματα θέματος σε ένα layout Plotly (πριν το πρώτο σχέδιο).
function themed(layout) {
  const c = plotColors();
  const out = { ...layout, paper_bgcolor: c.paper_bgcolor, plot_bgcolor: c.plot_bgcolor,
    font: { ...(layout.font || {}), color: c["font.color"] } };
  for (const ax of ["xaxis", "yaxis"]) {
    out[ax] = { gridcolor: c[`${ax}.gridcolor`], zerolinecolor: c[`${ax}.zerolinecolor`], ...(layout[ax] || {}) };
  }
  return out;
}

const PLOT_CONFIG = { responsive: true, displaylogo: false };

// ------------------------------------------------------------------ βοηθητικά
async function api(path, body) {
  const headers = { "X-Lang": lang };
  const opt = { headers };
  if (body !== undefined) {
    opt.method = "POST";
    headers["Content-Type"] = "application/json";
    opt.body = JSON.stringify(body);
  }
  const r = await fetch(path, opt);
  const js = await r.json().catch(() => ({ error: `HTTP ${r.status}` }));
  if (!r.ok) {
    const e = new Error(js.error || `HTTP ${r.status}`);
    e.code = js.code;
    throw e;
  }
  return js;
}

function el(tag, attrs = {}, ...children) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") n.className = v;
    else if (k === "text") n.textContent = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else if (v !== false && v != null) n.setAttribute(k, v === true ? "" : v);
  }
  for (const c of children) if (c != null) n.append(c);
  return n;
}

function msg(kind, text) {
  return el("div", { class: `msg ${kind}`, text });
}

// Μήνυμα από τον server ή έτοιμο κείμενο (δεν αλλάζει με τη γλώσσα).
function setStatus(kind, text) {
  state.status = null;
  const box = $("#status");
  box.replaceChildren();
  if (text) box.append(msg(kind, text));
}

// Μήνυμα του UI: ξαναγράφεται στη νέα γλώσσα όταν αλλάζει.
function setStatusT(kind, key, params) {
  setStatus(kind, t(key, params));
  state.status = { kind, key, params };
}

function fmt(v, digits = 1) {
  if (v == null || Number.isNaN(v)) return "–";
  return Number(v).toLocaleString(lang === "en" ? "en-GB" : "el-GR",
    { minimumFractionDigits: 0, maximumFractionDigits: digits });
}

function isoDate(d) {
  const z = new Date(d.getTime() - d.getTimezoneOffset() * 60000);
  return z.toISOString().slice(0, 10);
}

function ddmmyyyy(iso) {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}

function bufToB64(buf) {
  const bytes = new Uint8Array(buf);
  let s = "";
  for (let i = 0; i < bytes.length; i += 0x8000) {
    s += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(s);
}

function renderTable(table, columns, rows) {
  table.replaceChildren();
  const thead = el("thead", {}, el("tr", {}, ...columns.map((c) => el("th", { text: term(c) }))));
  const tbody = el("tbody");
  for (const row of rows) {
    tbody.append(el("tr", {}, ...row.map((v) => {
      const num = typeof v === "number";
      return el("td", { class: num ? "num" : "", text: num ? fmt(v, 2) : term(v ?? "") });
    })));
  }
  table.append(thead, tbody);
}

function currentRegion() {
  return state.regions[$("#region").value];
}

// ------------------------------------------------------------------ πλαϊνή μπάρα
async function init() {
  applyStaticText();
  $("#lang").addEventListener("change", () => setLang($("#lang").value));
  $("#theme-toggle").addEventListener("click", () => setTheme(theme() === "dark" ? "light" : "dark"));

  try {
    state.catalog = await api("/api/regions");
  } catch (e) {
    setStatusT("error", "server_down", { err: e.message });
    return;
  }
  for (const r of state.catalog.regions) {
    r.search = norm([r.name, r.name_en, r.en, r.key, r.code, r.group, EN_TERMS[r.group]].join(" "));
    state.regions[r.key] = r;
  }

  const group = $("#group");
  fillGroups();
  group.addEventListener("change", () => {
    $("#region-search").value = "";
    fillRegions();
  });

  const search = $("#region-search");
  search.addEventListener("input", fillRegions);
  search.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown") { e.preventDefault(); $("#region").focus(); }
    if (e.key === "Enter") { e.preventDefault(); $("#region").focus(); }
    if (e.key === "Escape") { search.value = ""; fillRegions(); }
  });
  $("#region").addEventListener("change", onRegionChange);

  group.value = state.regions.CY ? state.regions.CY.group : state.catalog.groups[0];
  fillRegions("CY");

  const maxDate = state.catalog.max_date;
  const end = new Date(maxDate);
  const start = new Date(end);
  start.setDate(start.getDate() - 29);
  for (const id of ["#start", "#end"]) $(id).max = maxDate;
  $("#start").value = isoDate(start);
  $("#end").value = maxDate;

  for (const [input, out] of [["#threshold", "#threshold-out"], ["#window", "#window-out"], ["#elev", "#elev-out"]]) {
    $(input).addEventListener("input", () => { $(out).value = $(input).value; });
  }

  $("#csv-file").addEventListener("change", onCsvFile);
  $("#csv-time").addEventListener("change", fillCsvPvCols);
  $("#run").addEventListener("click", run);
  $("#download").addEventListener("click", downloadCsv);
  $("#drop-select").addEventListener("change", () => loadDay(Number($("#drop-select").value)));
  for (const b of document.querySelectorAll("#tabs button")) {
    b.addEventListener("click", () => showTab(b.dataset.tab));
  }

  setStatusT("info", "intro");
}

// Ήπειροι: όλες εμφανίζονται· όσες δεν έχουν ακόμα πηγή δεδομένων είναι ανενεργές.
function fillGroups() {
  const group = $("#group");
  const prev = group.value;
  group.replaceChildren(...state.catalog.groups.map((g) => {
    const n = state.catalog.regions.filter((r) => r.group === g).length;
    return el("option", { value: g, disabled: n === 0, text: n ? `${term(g)} (${n})` : t("no_data_yet", { g: term(g) }) });
  }));
  if (prev) group.value = prev;
}

// Αναζήτηση χωρίς τόνους και πεζά/κεφαλαία: «κυπρος» βρίσκει «Κύπρος».
function norm(s) {
  return String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/ς/g, "σ");
}

const collators = {
  el: new Intl.Collator("el", { sensitivity: "base", numeric: true }),
  en: new Intl.Collator("en", { sensitivity: "base", numeric: true }),
};

function fillRegions(preferKey) {
  const g = $("#group").value;
  const q = norm($("#region-search").value.trim());
  const sel = $("#region");
  const prev = typeof preferKey === "string" ? preferKey : sel.value;

  // Με κείμενο αναζήτησης ψάχνει σε όλες τις ηπείρους· αλλιώς δείχνει την επιλεγμένη ήπειρο.
  const words = q.split(/\s+/).filter(Boolean);
  const list = state.catalog.regions
    .filter((r) => (words.length ? words.every((w) => r.search.includes(w)) : r.group === g))
    .sort((a, b) => collators[lang].compare(regionName(a), regionName(b)));

  sel.replaceChildren(...list.map((r) =>
    el("option", { value: r.key, text: words.length && r.group !== g ? `${regionName(r)}  ·  ${term(r.group)}` : regionName(r) })));
  $("#region-hint").textContent = words.length && list.length ? t("results_all", { n: list.length }) : "";

  if (!list.length) {
    sel.append(el("option", { disabled: true, text: t("no_country") }));
    return;
  }
  sel.value = list.some((r) => r.key === prev) ? prev : list[0].key;
  onRegionChange();
}

function onRegionChange() {
  const r = currentRegion();
  if (!r) return;
  if ($("#group").value !== r.group) $("#group").value = r.group;   // αποτέλεσμα από άλλη ήπειρο
  $("#region-note").textContent = regionNote(r) || "";

  $("#key-box").hidden = !r.key_env;
  if (r.key_env) {
    $("#key-label").textContent = t("api_key", { env: r.key_env });
    $("#api-key").placeholder = r.key_from_env ? t("key_from_env") : "";
    $("#key-link").href = r.key_link;
    $("#key-link").textContent = r.key_link;
  }
  $("#csv-box").hidden = r.source !== "csv";

  const src = $("#sources");
  src.replaceChildren(el("p", { text: t("sources") }),
    ...[regionSource(r), t("src_irr"), t("src_cloud"), t("src_dust"), t("src_image", { name: satName(r.satellite) })]
      .map((s) => el("p", { text: `• ${s}` })));
}

async function onCsvFile() {
  const f = $("#csv-file").files[0];
  state.csv = null;
  $("#csv-opts").hidden = true;
  if (!f) return;
  try {
    const content_b64 = bufToB64(await f.arrayBuffer());
    const prev = await api("/api/csv/preview", { content_b64 });
    state.csv = { content_b64, columns: prev.columns, name: f.name, size: f.size };
    const sel = $("#csv-time");
    sel.replaceChildren(...prev.columns.map((c) => el("option", { value: c, text: c })));
    fillCsvPvCols();
    $("#csv-opts").hidden = false;
  } catch (e) {
    setStatus("error", e.message);
  }
}

function fillCsvPvCols() {
  const time = $("#csv-time").value;
  const box = $("#csv-pv");
  box.replaceChildren(...state.csv.columns.filter((c) => c !== time).map((c) =>
    el("label", {}, el("input", { type: "checkbox", value: c }), c)));
}

function params() {
  const r = currentRegion();
  const p = {
    region: r.key,
    start: $("#start").value,
    end: $("#end").value,
    api_key: r.key_env ? $("#api-key").value.trim() : "",
  };
  if (r.source === "csv") {
    p.csv = state.csv && {
      content_b64: state.csv.content_b64,
      time_col: $("#csv-time").value,
      pv_cols: [...document.querySelectorAll("#csv-pv input:checked")].map((i) => i.value),
      in_utc: $("#csv-utc").checked,
      unit: $("#csv-unit").value,
    };
  }
  return p;
}

function detectParams() {
  return {
    dataset_id: state.dataset.dataset_id,
    pv_cols: state.pvCols,
    threshold: Number($("#threshold").value),
    method: document.querySelector("input[name=method]:checked").value,
    max_window: Number($("#window").value),
    min_elev: Number($("#elev").value),
    top_n: Math.max(1, Math.min(200, Number($("#top-n").value) || 10)),
    weather: $("#weather").checked,
  };
}

function setBusy(on, key, params) {
  state.busy = on;
  $("#run").disabled = on;
  if (on) setStatusT("info busy", key, params);
}

// ------------------------------------------------------------------ εκτέλεση
async function run() {
  if (state.busy) return;
  const r = currentRegion();
  if (!r) return setStatusT("warn", "pick_region");
  const p = params();
  if (!p.start || !p.end) return setStatusT("warn", "pick_dates");
  if (r.source === "csv" && (!p.csv || !p.csv.pv_cols.length)) return setStatusT("warn", "need_csv");
  const key = JSON.stringify([p.region, p.start, p.end, p.api_key,
    p.csv ? [state.csv.name, state.csv.size, p.csv.time_col, p.csv.pv_cols, p.csv.in_utc, p.csv.unit] : null]);

  try {
    if (!state.dataset || state.datasetKey !== key) {
      setBusy(true, "loading_gen", { src: regionSource(r) });
      state.dataset = await api("/api/load", p);
      state.datasetKey = key;
      state.pvCols = state.dataset.default_pv_cols;
      renderDataset();
    }
    await detect();
  } catch (e) {
    $("#results").hidden = !state.result;
    setStatus("error", e.message);
  } finally {
    setBusy(false);
  }
}

async function detect(retry = true) {
  if (!state.pvCols.length) {
    state.result = null;
    showNoPvCols();
    return;
  }
  const dp = detectParams();
  setBusy(true, dp.weather ? "finding_weather" : "finding");
  try {
    state.result = await api("/api/drops", dp);
  } catch (e) {
    if (e.code === "dataset_missing" && retry) {   // ο server έκανε επανεκκίνηση
      state.dataset = null;
      state.datasetKey = null;
      setBusy(false);
      return run();
    }
    throw e;
  }
  setStatus(null);
  renderResult();
}

function showNoPvCols() {
  $("#results").hidden = false;
  $("#dataset-box").open = true;
  $("#tabs").hidden = true;
  hideTabs();
  $("#result-title").textContent = "";
  $("#result-caption").textContent = "";
  $("#result-warnings").replaceChildren();
  setStatusT("warn", "pick_pv");
}

function renderDataset(keepOpen = false) {
  const ds = state.dataset;
  const box = $("#pv-cols");
  box.replaceChildren(...ds.columns.map((c) =>
    el("label", {}, el("input", {
      type: "checkbox", value: c, checked: state.pvCols.includes(c),
      onchange: onPvColsChange,
    }), term(c))));
  $("#tsoc-note").hidden = !ds.is_tsoc;
  $("#dataset-caption").textContent = t("dataset_caption", { src: ds.source_info, tz: ds.timezone, n: fmt(ds.n_rows, 0) });
  renderTable($("#preview"), ds.preview.columns, ds.preview.rows);
  if (!keepOpen) $("#dataset-box").open = !ds.default_pv_cols.length;
  $("#results").hidden = false;
}

async function onPvColsChange() {
  state.pvCols = [...document.querySelectorAll("#pv-cols input:checked")].map((i) => i.value);
  if (state.busy) return;
  try {
    await detect();
  } catch (e) {
    setStatus("error", e.message);
  } finally {
    setBusy(false);
  }
}

// Μετά από αλλαγή γλώσσας: ξαναγράφονται όλα τα κείμενα που φτιάχνει το JS.
function rerenderAll() {
  if (state.status) setStatusT(state.status.kind, state.status.key, state.status.params);
  if (!state.catalog) return;
  fillGroups();
  fillRegions();
  if (state.dataset) renderDataset(true);
  if (state.result) renderResult(true);
  else if (state.dataset && !state.pvCols.length) showNoPvCols();
}

// ------------------------------------------------------------------ αποτελέσματα
function hideTabs() {
  for (const id of ["#tab-list", "#tab-day", "#tab-math"]) $(id).hidden = true;
}

function showTab(name) {
  for (const b of document.querySelectorAll("#tabs button")) b.classList.toggle("active", b.dataset.tab === name);
  hideTabs();
  $(`#tab-${name}`).hidden = false;
  if (name === "day" && state.result?.drops.length && !state.day) loadDay(Number($("#drop-select").value) || 0);
  // Το Plotly χρειάζεται νέο μέγεθος όταν εμφανίζεται κρυμμένο γράφημα.
  for (const c of document.querySelectorAll(`#tab-${name} .js-plotly-plot`)) Plotly.Plots.resize(c);
}

function renderResult(keepDay = false) {
  const r = state.result;
  const reg = state.regions[r.region.key];
  $("#results").hidden = false;
  $("#result-title").textContent = t("result_title", {
    name: reg ? regionName(reg) : r.region.name, n: r.drops.length, th: r.threshold,
    d0: ddmmyyyy(r.start), d1: ddmmyyyy(r.end),
  });
  $("#result-caption").textContent = t("result_caption", {
    res: fmt(r.resolution_min, 0), max: fmt(r.pv_max, 0), min: fmt(r.min_mw, 0), run: r.run_id,
  });

  const warns = $("#result-warnings");
  warns.replaceChildren(...(state.dataset.warnings || []).map((w) => msg("warn", w)));
  if (r.hourly_warning) warns.append(msg("warn", t("hourly_warning")));
  const errDays = Object.keys(r.weather_errors || {});
  if (errDays.length) warns.append(msg("warn", t("weather_missing", { n: errDays.length })));

  const selected = $("#drop-select").value;
  if (!keepDay) state.day = null;
  if (!r.drops.length) {
    $("#tabs").hidden = true;
    hideTabs();
    warns.append(msg("info", t("no_drops")));
    return;
  }
  $("#tabs").hidden = false;

  renderTable($("#drops-table"), r.table.columns, r.table.rows);
  $("#drop-select").replaceChildren(...r.drops.map((d) => el("option", { value: d.index, text: d.label })));
  if (keepDay && selected !== "") $("#drop-select").value = selected;
  renderMath();
  if (keepDay && state.day) renderDay();

  const active = document.querySelector("#tabs button.active")?.dataset.tab || "list";
  showTab(active);
}

function downloadCsv() {
  const r = state.result;
  if (!r) return;
  const q = (v) => {
    const s = v == null ? "" : String(v);
    return /[",\n;]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
  };
  const lines = [r.table.columns.map((c) => q(term(c))).join(","),
    ...r.table.rows.map((row) => row.map((v) => q(term(v))).join(","))];
  const blob = new Blob(["﻿" + lines.join("\r\n")], { type: "text/csv;charset=utf-8" });
  const a = el("a", { href: URL.createObjectURL(blob), download: `drops_${r.region.key}_${r.start}_${r.end}.csv` });
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ------------------------------------------------------------------ ανάλυση ημέρας
let dayRequest = 0;

async function loadDay(index) {
  const req = ++dayRequest;
  $("#day-content").hidden = true;
  $("#day-status").replaceChildren(msg("info busy", t("loading_day")));
  try {
    const d = await api("/api/day", { dataset_id: state.dataset.dataset_id, index });
    if (req !== dayRequest) return;
    state.day = d;
    $("#day-status").replaceChildren();
    $("#day-content").hidden = false;
    renderDay();
  } catch (e) {
    if (req !== dayRequest) return;
    $("#day-status").replaceChildren(msg("error", e.message));
  }
}

function metric(label, value, sub) {
  return el("div", { class: "metric" },
    el("div", { class: "label", text: label }),
    el("div", { class: "value", text: value }),
    sub ? el("div", { class: "sub", text: sub }) : null);
}

function renderDay() {
  const { drop: d, analysis: a } = state.day;
  const tz = state.result.region.timezone;

  $("#metrics").replaceChildren(
    metric(t("m_drop"), `${fmt(d.drop_pct_raw)}%`, `${fmt(d.mw_start, 0)} → ${fmt(d.mw_min, 0)} MW`),
    metric(t("m_norm"), `${fmt(d.drop_pct_norm)}%`),
    metric(t("m_time"), t("m_minutes", { n: fmt(d.minutes_to_min, 0) }), t("m_rate", { n: fmt(d.ramp_mw_per_min) })),
    metric(t("m_irr"), a.irr_drop_pct != null ? `${fmt(a.irr_drop_pct, 0)}%` : "–"),
    metric(t("m_cause"), term(a.cause) || "–", term(a.cause_detail) || ""),
  );
  $("#day-caption").textContent = t("day_caption", {
    s: d.start_hm, m: d.min_hm, tz, off: d.utc_offset, su: d.start_utc_hm, mu: d.min_utc_hm,
  });

  // --- γράφημα ημέρας: Φ/Β (MW) + δείκτης καθαρού ουρανού
  const traces = [{
    x: state.day.pv.t, y: state.day.pv.mw, name: t("tr_pv"), type: "scatter", mode: "lines",
    line: { color: "#d4a017", width: 3 },
  }];
  if (state.day.spatial) {
    traces.push({
      x: state.day.spatial.t, y: state.day.spatial.k_mean, name: t("tr_k"),
      yaxis: "y2", type: "scatter", mode: "lines", line: { color: "#1f77b4" },
    }, {
      x: state.day.spatial.t, y: state.day.spatial.clear_frac, name: t("tr_clear"),
      yaxis: "y2", type: "scatter", mode: "lines", line: { color: "#7f7f7f", dash: "dot" },
    });
  }
  Plotly.react("day-chart", traces, themed({
    height: 430, hovermode: "x unified", margin: { t: 30, r: 60, l: 60, b: 40 },
    legend: { orientation: "h", y: -0.2 },
    xaxis: { title: t("ax_local", { tz, date: d.date_label }) },
    yaxis: { title: "MW" },
    yaxis2: { title: t("ax_k"), overlaying: "y", side: "right", range: [0, 1.3], showgrid: false },
    shapes: [{
      type: "rect", xref: "x", yref: "paper", x0: d.start_local, x1: d.recovery_local || d.min_local,
      y0: 0, y1: 1, fillcolor: "red", opacity: 0.12, line: { width: 0 },
    }],
    annotations: [{ x: d.start_local, y: 1, xref: "x", yref: "paper", text: t("ann_drop"), showarrow: false,
      xanchor: "left", yanchor: "bottom" }],
  }), PLOT_CONFIG);

  // --- χάρτες σημείων
  const maps = $("#maps");
  for (const old of maps.querySelectorAll(".js-plotly-plot")) Plotly.purge(old);
  maps.replaceChildren();
  for (const m of state.day.maps) {
    const div = el("div", { class: "map" });
    maps.append(div);
    const title = t("map_title", { title: t(m.kind === "before" ? "map_before" : "map_min"), local: m.local, utc: m.utc });
    Plotly.newPlot(div, [{
      x: m.points.map((p) => p.lon), y: m.points.map((p) => p.lat),
      text: state.day.named_points ? m.points.map((p) => p.name) : undefined,
      customdata: m.points.map((p) => p.name),
      mode: state.day.named_points ? "markers+text" : "markers", textposition: "top center", type: "scatter",
      marker: { size: 16, color: m.points.map((p) => p.k), colorscale: "RdYlGn", cmin: 0, cmax: 1.1,
        showscale: true, colorbar: { title: "k" }, line: { width: 1, color: "#555" } },
      hovertemplate: "%{customdata}<br>k = %{marker.color:.2f}<extra></extra>",
    }], themed({
      title: { text: title, font: { size: 14 } }, height: 340, margin: { l: 40, r: 10, t: 50, b: 30 },
      xaxis: { title: "lon" }, yaxis: { title: "lat", scaleanchor: "x" },
    }), PLOT_CONFIG);
  }
  $("#maps-caption").hidden = !state.day.maps.length;

  // --- δορυφορικές εικόνες
  const sat = state.day.satellite;
  $("#sat-title").textContent = t("sat_title", { name: satName(sat.key), step: sat.step });
  if (!sat.layers.includes(state.layer)) state.layer = sat.layers[0];
  $("#sat-layers").replaceChildren(...sat.layers.map((id) =>
    el("label", {}, el("input", {
      type: "radio", name: "sat-layer", value: id, checked: id === state.layer,
      onchange: () => { state.layer = id; renderImages(); },
    }), layerLabel(id))));
  $("#sat-caption").textContent = t("sat_caption", { name: satName(sat.key), archive: sat.archive });
  renderImages();

  // --- μετρικές / λάθη
  $("#metrics-json").textContent = JSON.stringify(a, null, 2);
  const errs = state.day.weather_errors || {};
  $("#day-errors").replaceChildren(...Object.entries(errs).map(([k, v]) =>
    msg("warn", `${I18N[lang][`err_${k}`] ? t(`err_${k}`) : k}: ${v}`)));
}

// ------------------------------------------------------------------ δορυφορικές εικόνες
// Ο browser φέρνει τις εικόνες απευθείας από EUMETSAT / NASA GIBS (επιτρέπουν CORS) και τις
// κρατά στη δική του Cache Storage. Ο server δεν κατεβάζει ούτε αποθηκεύει εικόνες.
const IMG_CACHE = "pvdrops-satellite-v1";
const IMG_CACHE_MAX = 200;          // μέγιστος αριθμός εικόνων στην cache του browser
let imagesRender = 0;

async function openImageCache() {
  try {
    return "caches" in window ? await caches.open(IMG_CACHE) : null;
  } catch {
    return null;                    // π.χ. ιδιωτική περιήγηση χωρίς Cache Storage
  }
}

// Το GIBS δίνει ομοιόμορφη (γκρι/διάφανη) εικόνα όταν δεν έχει δεδομένα για εκείνη τη στιγμή.
async function isBlankImage(blob) {
  try {
    const bmp = await createImageBitmap(blob);
    const c = document.createElement("canvas");
    c.width = c.height = 40;
    const ctx = c.getContext("2d");
    ctx.drawImage(bmp, 0, 0, 40, 40);
    const d = ctx.getImageData(0, 0, 40, 40).data;
    let s = 0, s2 = 0;
    const n = d.length / 4;
    for (let i = 0; i < d.length; i += 4) {
      const g = 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2];
      s += g;
      s2 += g * g;
    }
    const mean = s / n;
    return Math.sqrt(Math.max(0, s2 / n - mean * mean)) < 2;
  } catch {
    return false;
  }
}

async function trimImageCache(store) {
  const keys = await store.keys();
  for (const k of keys.slice(0, Math.max(0, keys.length - IMG_CACHE_MAX))) await store.delete(k);
}

// Επιστρέφει blob: URL για την εικόνα ή null αν δεν υπάρχει. Δοκιμάζει τις διευθύνσεις με
// τη σειρά (MTG: πρώτα με ακτογραμμή, μετά χωρίς).
async function satelliteImage(urls) {
  const store = await openImageCache();
  for (const url of urls) {
    try {
      const cached = store && await store.match(url);
      if (cached) return URL.createObjectURL(await cached.blob());

      const resp = await fetch(url, { mode: "cors" });
      if (!resp.ok || !(resp.headers.get("content-type") || "").startsWith("image")) continue;
      const blob = await resp.clone().blob();
      if (await isBlankImage(blob)) return null;     // δεν υπάρχουν δεδομένα (δεν αποθηκεύεται)
      if (store) {
        await store.put(url, resp);
        trimImageCache(store);
      }
      return URL.createObjectURL(blob);
    } catch {
      /* δίκτυο ή μη έγκυρη απάντηση: δοκίμασε την επόμενη διεύθυνση */
    }
  }
  return null;
}

function renderImages() {
  const sat = state.day.satellite;
  const box = $("#sat-images");
  const info = $("#sat-info");
  const req = ++imagesRender;
  for (const u of state.objectUrls.splice(0)) URL.revokeObjectURL(u);
  info.replaceChildren();
  let missing = 0;

  box.replaceChildren(...sat.moments.map((m) => {
    const urls = m.urls[state.layer];
    const caption = t("mom_caption", { title: t(`mom_${m.kind}`), local: m.local, utc: m.utc });
    const slot = el("div", { class: "img-slot" }, msg("info busy", t("loading_img")));
    const fig = el("figure", {}, slot, el("figcaption", { text: caption }),
      el("a", { href: urls[0], target: "_blank", rel: "noopener", text: t("open_img") }));

    satelliteImage(urls).then((src) => {
      if (req !== imagesRender) {                     // ο χρήστης άλλαξε πτώση/τύπο εικόνας
        if (src) URL.revokeObjectURL(src);
        return;
      }
      if (src) {
        state.objectUrls.push(src);
        slot.replaceChildren(el("img", { src, alt: caption }));
        return;
      }
      slot.replaceChildren(msg("warn", t("no_img", { caption })));
      if (++missing === 1 && sat.key !== "mtg") {
        info.append(msg("info", t("gibs_info", { archive: sat.archive, scan: m.scan_utc })));
      }
    });
    return fig;
  }));
}

// ------------------------------------------------------------------ σύνοψη και εξίσωση
function renderMath() {
  const box = $("#math-content");
  for (const old of box.querySelectorAll(".js-plotly-plot")) Plotly.purge(old);
  box.replaceChildren();
  const s = state.result.summary;
  if (!s) {
    box.append(msg("info", t("math_need_weather")));
    return;
  }
  box.append(
    el("p", {}, el("b", { text: t("math_title") })),
    el("p", { class: "caption", text: t("math_caption") }),
  );

  const reg = s.regression;
  if (reg) {
    const eq = el("div", { class: "equation" });
    eq.innerHTML = `ΔP<sub>PV</sub> [%] = ${reg.a.toFixed(2)} · ΔG<sub>sat</sub> [%] ` +
      `${reg.b >= 0 ? "+" : "−"} ${Math.abs(reg.b).toFixed(1)}` +
      `&emsp;&emsp;R² = ${reg.r2 == null ? "–" : reg.r2.toFixed(2)}, n = ${reg.n}`;
    box.append(eq);
  }

  const scatter = el("div", { class: "chart" });
  const bars = el("div", { class: "chart" });
  box.append(scatter, bars);

  const causes = [...new Set(s.points.map((p) => p.cause))];
  const traces = causes.map((c) => {
    const pts = s.points.filter((p) => p.cause === c);
    return { x: pts.map((p) => p.x), y: pts.map((p) => p.y), text: pts.map((p) => p.label), name: term(c),
      mode: "markers", type: "scatter", marker: { size: 10 },
      hovertemplate: `%{text}<br>${t("hover_irr")} %{x:.1f}%<br>${t("hover_pv")} %{y:.1f}%<extra>%{fullData.name}</extra>` };
  });
  traces.push({ x: [0, 100], y: [0, 100], mode: "lines", name: "y = x", line: { color: "gray", dash: "dash" } });
  if (reg) {
    traces.push({ x: [0, 100], y: [reg.b, reg.a * 100 + reg.b], mode: "lines",
      name: `y = ${reg.a.toFixed(2)}·x + ${reg.b.toFixed(1)}  (R² = ${reg.r2 == null ? "–" : reg.r2.toFixed(2)})` });
  }
  Plotly.newPlot(scatter, traces, themed({
    height: 480, xaxis: { title: t("ax_irr_drop"), range: [0, 100] },
    yaxis: { title: t("ax_pv_drop"), range: [0, 100] }, margin: { t: 20 },
  }), PLOT_CONFIG);

  Plotly.newPlot(bars, [{ x: s.counts.map((c) => term(c.cause)), y: s.counts.map((c) => c.n), type: "bar",
    marker: { color: "#d4a017" } }], themed({
    title: { text: t("by_cause") }, height: 380, yaxis: { title: t("count") },
  }), PLOT_CONFIG);
}

init();
