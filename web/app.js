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
  objectUrls: [],       // blob: URLs των εικόνων που εμφανίζονται (ελευθερώνονται στην αλλαγή)
};

// ------------------------------------------------------------------ βοηθητικά
async function api(path, body) {
  const opt = body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  };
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

function setStatus(kind, text) {
  const box = $("#status");
  box.replaceChildren();
  if (text) box.append(msg(kind, text));
}

function fmt(v, digits = 1) {
  if (v == null || Number.isNaN(v)) return "–";
  return Number(v).toLocaleString("el-GR", { minimumFractionDigits: 0, maximumFractionDigits: digits });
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
  const thead = el("thead", {}, el("tr", {}, ...columns.map((c) => el("th", { text: c }))));
  const tbody = el("tbody");
  for (const row of rows) {
    tbody.append(el("tr", {}, ...row.map((v) => {
      const num = typeof v === "number";
      return el("td", { class: num ? "num" : "", text: num ? fmt(v, 2) : (v ?? "") });
    })));
  }
  table.append(thead, tbody);
}

function currentRegion() {
  return state.regions[$("#region").value];
}

// ------------------------------------------------------------------ πλαϊνή μπάρα
async function init() {
  try {
    state.catalog = await api("/api/regions");
  } catch (e) {
    setStatus("error", `Δεν απαντά ο server: ${e.message}`);
    return;
  }
  for (const r of state.catalog.regions) {
    r.search = norm([r.name, r.en, r.key, r.code, r.group].join(" "));
    state.regions[r.key] = r;
  }

  // Ήπειροι: όλες εμφανίζονται· όσες δεν έχουν ακόμα πηγή δεδομένων είναι ανενεργές.
  const group = $("#group");
  for (const g of state.catalog.groups) {
    const n = state.catalog.regions.filter((r) => r.group === g).length;
    group.append(el("option", { value: g, disabled: n === 0, text: n ? `${g} (${n})` : `${g} – χωρίς δεδομένα ακόμα` }));
  }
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

  setStatus("info", "Διάλεξε περιοχή, ημερομηνίες και όριο και πάτα «Βρες drops».");
}

// Αναζήτηση χωρίς τόνους και πεζά/κεφαλαία: «κυπρος» βρίσκει «Κύπρος».
function norm(s) {
  return String(s).normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/ς/g, "σ");
}

const collator = new Intl.Collator("el", { sensitivity: "base", numeric: true });

function fillRegions(preferKey) {
  const g = $("#group").value;
  const q = norm($("#region-search").value.trim());
  const sel = $("#region");
  const prev = typeof preferKey === "string" ? preferKey : sel.value;

  // Με κείμενο αναζήτησης ψάχνει σε όλες τις ηπείρους· αλλιώς δείχνει την επιλεγμένη ήπειρο.
  const words = q.split(/\s+/).filter(Boolean);
  const list = state.catalog.regions
    .filter((r) => (words.length ? words.every((w) => r.search.includes(w)) : r.group === g))
    .sort((a, b) => collator.compare(a.name, b.name));

  sel.replaceChildren(...list.map((r) =>
    el("option", { value: r.key, text: words.length && r.group !== g ? `${r.name}  ·  ${r.group}` : r.name })));
  $("#region-hint").textContent = words.length
    ? (list.length ? `${list.length} αποτελέσματα σε όλες τις ηπείρους` : "") : "";

  if (!list.length) {
    sel.append(el("option", { disabled: true, text: "Δεν βρέθηκε καμία χώρα" }));
    return;
  }
  sel.value = list.some((r) => r.key === prev) ? prev : list[0].key;
  onRegionChange();
}

function onRegionChange() {
  const r = currentRegion();
  if (!r) return;
  if ($("#group").value !== r.group) $("#group").value = r.group;   // αποτέλεσμα από άλλη ήπειρο
  $("#region-note").textContent = r.note;

  $("#key-box").hidden = !r.key_env;
  if (r.key_env) {
    $("#key-label").textContent = `Κλειδί API (${r.key_env})`;
    $("#api-key").placeholder = r.key_from_env ? "από μεταβλητή περιβάλλοντος του server" : "";
    $("#key-link").href = r.key_link;
    $("#key-link").textContent = r.key_link;
  }
  $("#csv-box").hidden = r.source !== "csv";

  const src = $("#sources");
  src.replaceChildren(el("p", { text: "Πηγές:" }),
    ...[r.source_info, ...state.catalog.weather_sources, `Εικόνα: ${r.satellite}`]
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
    const t = $("#csv-time");
    t.replaceChildren(...prev.columns.map((c) => el("option", { value: c, text: c })));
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

function setBusy(on, text) {
  state.busy = on;
  $("#run").disabled = on;
  if (on) setStatus("info busy", text);
}

// ------------------------------------------------------------------ εκτέλεση
async function run() {
  if (state.busy) return;
  const r = currentRegion();
  if (!r) return setStatus("warn", "Διάλεξε χώρα / σύστημα από τη λίστα.");
  const p = params();
  if (!p.start || !p.end) return setStatus("warn", "Διάλεξε ημερομηνία αρχής και τέλους.");
  if (r.source === "csv" && (!p.csv || !p.csv.pv_cols.length)) {
    return setStatus("warn", "Ανέβασε CSV (στήλη χρόνου + στήλη MW ή kW) και διάλεξε τις στήλες στην πλαϊνή μπάρα.");
  }
  const key = JSON.stringify([p.region, p.start, p.end, p.api_key,
    p.csv ? [state.csv.name, state.csv.size, p.csv.time_col, p.csv.pv_cols, p.csv.in_utc, p.csv.unit] : null]);

  try {
    if (!state.dataset || state.datasetKey !== key) {
      setBusy(true, `Λήψη παραγωγής: ${r.source_info}…`);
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
    $("#results").hidden = false;
    $("#dataset-box").open = true;
    $("#tabs").hidden = true;
    hideTabs();
    $("#result-title").textContent = "";
    setStatus("warn", "Διάλεξε τη στήλη των φωτοβολταϊκών.");
    return;
  }
  const dp = detectParams();
  setBusy(true, dp.weather ? "Εύρεση drops και λήψη καιρικών δεδομένων…" : "Εύρεση drops…");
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

function renderDataset() {
  const ds = state.dataset;
  const box = $("#pv-cols");
  box.replaceChildren(...ds.columns.map((c) =>
    el("label", {}, el("input", {
      type: "checkbox", value: c, checked: ds.default_pv_cols.includes(c),
      onchange: onPvColsChange,
    }), c)));
  $("#tsoc-note").hidden = !ds.is_tsoc;
  $("#dataset-caption").textContent = `Πηγή: ${ds.source_info}. Όλοι οι χρόνοι σε τοπική ώρα (${ds.timezone}). ` +
    `${fmt(ds.n_rows, 0)} γραμμές.`;
  renderTable($("#preview"), ds.preview.columns, ds.preview.rows);
  $("#dataset-box").open = !ds.default_pv_cols.length;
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

function renderResult() {
  const r = state.result;
  $("#results").hidden = false;
  $("#result-title").textContent =
    `${r.region.name}: βρέθηκαν ${r.drops.length} πτώσεις ≥ ${r.threshold}% ` +
    `(${ddmmyyyy(r.start)} – ${ddmmyyyy(r.end)})`;
  $("#result-caption").textContent =
    `Ανάλυση δεδομένων: ${fmt(r.resolution_min, 0)} λεπτά · μέγιστη παραγωγή περιόδου ${fmt(r.pv_max, 0)} MW · ` +
    `αγνοούνται πτώσεις που ξεκινούν κάτω από ${fmt(r.min_mw, 0)} MW. ` +
    `Αποθηκεύτηκε στη βάση ως εκτέλεση #${r.run_id}.`;

  const warns = $("#result-warnings");
  warns.replaceChildren(...(state.dataset.warnings || []).map((w) => msg("warn", w)));
  if (r.hourly_warning) {
    warns.append(msg("warn", "Τα δεδομένα είναι ωριαία: σύντομες πτώσεις από μεμονωμένα σύννεφα «σβήνουν» στον μέσο όρο της ώρας. " +
      "Οι πτώσεις που βρίσκονται είναι κυρίως μεγάλης διάρκειας (μέτωπα, καθολική νέφωση, περικοπές)."));
  }
  const errDays = Object.keys(r.weather_errors || {});
  if (errDays.length) {
    warns.append(msg("warn", `Λείπουν κάποια καιρικά δεδομένα για ${errDays.length} μέρα(-ες) ` +
      `(π.χ. το ERA5 έχει ~5 μέρες καθυστέρηση). Λεπτομέρειες στην «Ανάλυση ημέρας».`));
  }

  state.day = null;
  if (!r.drops.length) {
    $("#tabs").hidden = true;
    hideTabs();
    warns.append(msg("info", "Καμία πτώση πάνω από το όριο. Δοκίμασε μικρότερο ποσοστό ή άλλες ημερομηνίες."));
    return;
  }
  $("#tabs").hidden = false;

  renderTable($("#drops-table"), r.table.columns, r.table.rows);
  $("#drop-select").replaceChildren(...r.drops.map((d) => el("option", { value: d.index, text: d.label })));
  renderMath();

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
  const lines = [r.table.columns.map(q).join(","), ...r.table.rows.map((row) => row.map(q).join(","))];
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
  $("#day-status").replaceChildren(msg("info busy", "Φόρτωση ανάλυσης ημέρας…"));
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
    metric("Πτώση", `${fmt(d.drop_pct_raw)}%`, `${fmt(d.mw_start, 0)} → ${fmt(d.mw_min, 0)} MW`),
    metric("Διορθωμένη για τον ήλιο", `${fmt(d.drop_pct_norm)}%`),
    metric("Χρόνος έως ελάχιστο", `${fmt(d.minutes_to_min, 0)} λεπτά`, `${fmt(d.ramp_mw_per_min)} MW/λεπτό`),
    metric("Πτώση ακτινοβολίας (δορυφόρος)", a.irr_drop_pct != null ? `${fmt(a.irr_drop_pct, 0)}%` : "–"),
    metric("Εκτίμηση αιτίας", a.cause || "–", a.cause_detail || ""),
  );
  $("#day-caption").textContent = d.caption;

  // --- γράφημα ημέρας: Φ/Β (MW) + δείκτης καθαρού ουρανού
  const traces = [{
    x: state.day.pv.t, y: state.day.pv.mw, name: "Φωτοβολταϊκά (MW)", type: "scatter", mode: "lines",
    line: { color: "#d4a017", width: 3 },
  }];
  if (state.day.spatial) {
    traces.push({
      x: state.day.spatial.t, y: state.day.spatial.k_mean, name: "Δείκτης καθαρού ουρανού k (μέσος)",
      yaxis: "y2", type: "scatter", mode: "lines", line: { color: "#1f77b4" },
    }, {
      x: state.day.spatial.t, y: state.day.spatial.clear_frac, name: "Ποσοστό σημείων χωρίς σύννεφο",
      yaxis: "y2", type: "scatter", mode: "lines", line: { color: "#7f7f7f", dash: "dot" },
    });
  }
  Plotly.react("day-chart", traces, {
    height: 430, hovermode: "x unified", margin: { t: 30, r: 60, l: 60, b: 40 },
    legend: { orientation: "h", y: -0.2 },
    xaxis: { title: `τοπική ώρα (${tz}) – ${d.date_label}` },
    yaxis: { title: "MW" },
    yaxis2: { title: "k (1 = καθαρός ουρανός)", overlaying: "y", side: "right", range: [0, 1.3], showgrid: false },
    shapes: [{
      type: "rect", xref: "x", yref: "paper", x0: d.start_local, x1: d.recovery_local || d.min_local,
      y0: 0, y1: 1, fillcolor: "red", opacity: 0.12, line: { width: 0 },
    }],
    annotations: [{ x: d.start_local, y: 1, xref: "x", yref: "paper", text: "πτώση", showarrow: false,
      xanchor: "left", yanchor: "bottom" }],
  }, { responsive: true, displaylogo: false });

  // --- χάρτες σημείων
  const maps = $("#maps");
  maps.replaceChildren();
  for (const m of state.day.maps) {
    const div = el("div", { class: "map" });
    maps.append(div);
    Plotly.newPlot(div, [{
      x: m.points.map((p) => p.lon), y: m.points.map((p) => p.lat),
      text: state.day.named_points ? m.points.map((p) => p.name) : undefined,
      customdata: m.points.map((p) => p.name),
      mode: state.day.named_points ? "markers+text" : "markers", textposition: "top center", type: "scatter",
      marker: { size: 16, color: m.points.map((p) => p.k), colorscale: "RdYlGn", cmin: 0, cmax: 1.1,
        showscale: true, colorbar: { title: "k" }, line: { width: 1, color: "#555" } },
      hovertemplate: "%{customdata}<br>k = %{marker.color:.2f}<extra></extra>",
    }], {
      title: { text: m.title, font: { size: 14 } }, height: 340, margin: { l: 40, r: 10, t: 50, b: 30 },
      xaxis: { title: "lon" }, yaxis: { title: "lat", scaleanchor: "x" },
    }, { responsive: true, displaylogo: false });
  }
  $("#maps-caption").hidden = !state.day.maps.length;

  // --- δορυφορικές εικόνες
  const sat = state.day.satellite;
  $("#sat-title").textContent = `Δορυφορική εικόνα (${sat.name}, ανά ${sat.step} λεπτά)`;
  if (!sat.layers.some((l) => l.id === state.layer)) state.layer = sat.layers[0].id;
  $("#sat-layers").replaceChildren(...sat.layers.map((l) =>
    el("label", {}, el("input", {
      type: "radio", name: "sat-layer", value: l.id, checked: l.id === state.layer,
      onchange: () => { state.layer = l.id; renderImages(); },
    }), l.label)));
  $("#sat-caption").textContent = `Πηγή εικόνας: ${sat.name}. Αρχείο: ${sat.archive}`;
  renderImages();

  // --- μετρικές / λάθη
  $("#metrics-json").textContent = JSON.stringify(a, null, 2);
  const errs = state.day.weather_errors || {};
  $("#day-errors").replaceChildren(...Object.entries(errs).map(([k, v]) => msg("warn", `${k}: ${v}`)));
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
    const slot = el("div", { class: "img-slot" }, msg("info busy", "Φόρτωση εικόνας…"));
    const fig = el("figure", {}, slot, el("figcaption", { text: m.caption }),
      el("a", { href: urls[0], target: "_blank", rel: "noopener", text: "Άνοιγμα εικόνας" }));

    satelliteImage(urls).then((src) => {
      if (req !== imagesRender) {                     // ο χρήστης άλλαξε πτώση/τύπο εικόνας
        if (src) URL.revokeObjectURL(src);
        return;
      }
      if (src) {
        state.objectUrls.push(src);
        slot.replaceChildren(el("img", { src, alt: m.caption }));
        return;
      }
      slot.replaceChildren(msg("warn", `${m.caption}: δεν υπάρχει εικόνα για αυτή τη στιγμή.`));
      if (++missing === 1 && sat.key !== "mtg") {
        info.append(msg("info", "Το NASA GIBS κρατά τις εικόνες GOES/Himawari μόνο για τις τελευταίες εβδομάδες. " +
          `Για παλαιότερες μέρες άνοιξε το αρχείο RAMMB/CIRA SLIDER: ${sat.archive} ` +
          `(διάλεξε ${m.scan_utc} UTC). Η ανάλυση με αριθμούς πιο πάνω δουλεύει κανονικά.`));
      }
    });
    return fig;
  }));
}

// ------------------------------------------------------------------ σύνοψη και εξίσωση
function renderMath() {
  const box = $("#math-content");
  box.replaceChildren();
  const s = state.result.summary;
  if (!s) {
    box.append(msg("info", "Ενεργοποίησε «Ανάλυση καιρού για όλες τις πτώσεις» για τη σύνοψη."));
    return;
  }
  box.append(
    el("p", {}, el("b", { text: "Σχέση πτώσης παραγωγής και πτώσης ακτινοβολίας από δορυφόρο" })),
    el("p", { class: "caption", text: "Αν η πτώση των φωτοβολταϊκών οφείλεται στα σύννεφα, τα σημεία πρέπει να είναι κοντά " +
      "στη διαγώνιο y = x. Σημεία ψηλά αριστερά (μεγάλη πτώση Φ/Β, μικρή πτώση ακτινοβολίας) " +
      "δείχνουν αιτία που δεν είναι ο καιρός." }),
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
    return { x: pts.map((p) => p.x), y: pts.map((p) => p.y), text: pts.map((p) => p.label), name: c,
      mode: "markers", type: "scatter", marker: { size: 10 },
      hovertemplate: "%{text}<br>ακτινοβολία %{x:.1f}%<br>Φ/Β %{y:.1f}%<extra>%{fullData.name}</extra>" };
  });
  traces.push({ x: [0, 100], y: [0, 100], mode: "lines", name: "y = x", line: { color: "gray", dash: "dash" } });
  if (reg) {
    traces.push({ x: [0, 100], y: [reg.b, reg.a * 100 + reg.b], mode: "lines",
      name: `y = ${reg.a.toFixed(2)}·x + ${reg.b.toFixed(1)}  (R² = ${reg.r2 == null ? "–" : reg.r2.toFixed(2)})` });
  }
  Plotly.newPlot(scatter, traces, {
    height: 480, xaxis: { title: "Πτώση ακτινοβολίας δορυφόρου (%)", range: [0, 100] },
    yaxis: { title: "Πτώση φωτοβολταϊκών (%)", range: [0, 100] }, margin: { t: 20 },
  }, { responsive: true, displaylogo: false });

  Plotly.newPlot(bars, [{ x: s.counts.map((c) => c.cause), y: s.counts.map((c) => c.n), type: "bar",
    marker: { color: "#d4a017" } }], {
    title: { text: "Πτώσεις ανά αιτία" }, height: 380, yaxis: { title: "Πλήθος" },
  }, { responsive: true, displaylogo: false });
}

init();
