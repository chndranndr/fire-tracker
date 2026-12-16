const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

const html = fs.readFileSync("index.html", "utf8");
const startMarker = "/* === MERATUS v2 Foundation Helpers (#10, #11, #19) === */";
const endMarker = "function closeProvenanceDrawer() {";
const start = html.indexOf(startMarker);
const end = html.indexOf(endMarker);
assert(start >= 0 && end > start, "v2 foundation helper block is missing from index.html");
const closeEnd = html.indexOf("}", end) + 1;

const adminIndex = JSON.parse(fs.readFileSync("data/admin-index.json", "utf8"));
const sourcesManifest = JSON.parse(fs.readFileSync("data/sources-manifest.json", "utf8"));
const regionsPayload = JSON.parse(fs.readFileSync("data/regions.json", "utf8"));
const hotspotsManifest = JSON.parse(fs.readFileSync("data/hotspots/manifest.json", "utf8"));
const kalDossier = JSON.parse(fs.readFileSync("data/dossiers/kalimantan.json", "utf8"));

const regions = regionsPayload.regions;
const regionById = {};
for (const r of regions) regionById[r.id] = r;

const domElements = {};
function getEl(id) {
  if (!domElements[id]) {
    domElements[id] = {
      id,
      textContent: "",
      innerHTML: "",
      className: "",
      value: "",
      classList: {
        _set: new Set(),
        add(c) { this._set.add(c); },
        remove(c) { this._set.delete(c); },
        toggle(c, cond) { if (cond) this._set.add(c); else this._set.delete(c); },
        contains(c) { return this._set.has(c); },
      },
      setAttribute() {},
      getAttribute() { return ""; },
      querySelectorAll() { return []; },
      addEventListener() {},
    };
  }
  return domElements[id];
}

const context = {
  window: {
    location: { pathname: "/index.html", search: "", hash: "" },
    history: {
      lastUrl: "/index.html",
      replaceState(_s, _t, url) { this.lastUrl = url; },
    },
  },
  document: {
    getElementById: getEl,
    querySelector() { return getEl("app-root"); },
    querySelectorAll() { return []; },
  },
  URLSearchParams,
  regions,
  regionById,
  hotspotsManifest,
  concessionManifest: JSON.parse(fs.readFileSync("data/concessions/manifest.json", "utf8")),
  dossiers: kalDossier.dossiers,
  pipelineStatus: { stale: false, pipelineStatus: "healthy" },
  firmsMeta: hotspotsManifest.meta,
  usingFallback: false,
  elTime: getEl("time-range"),
  elSearch: getEl("search"),
  state: {
    view: "overview",
    region: "indonesia",
    prov: "",
    kab: "",
    window: "all",
    sector: "",
    party: "",
    boundary: "",
    conf: "",
    platform: "",
    search: "",
    dates: ["2026-08-24", "2026-08-25", "2026-08-26", "2026-08-27"],
    dateIdx: 3,
  },
  currentDate() { return context.state.dates[context.state.dateIdx]; },
  nationalCountForDate(date) {
    return Object.values(hotspotsManifest.regions).reduce((sum, r) => {
      const d = (r.days || []).find((x) => x.date === date);
      return sum + (d ? d.count : 0);
    }, 0);
  },
  regionCountForDate(regionId, date) {
    const r = hotspotsManifest.regions[regionId];
    const d = r && (r.days || []).find((x) => x.date === date);
    return d ? d.count : 0;
  },
  filteredDossiers() {
    return context.dossiers.filter((d) => !context.state.prov || d.province === context.state.prov);
  },
  formatWib(val) { return String(val); },
  escapeHtml(s) { return String(s == null ? "" : s); },
  loadSelectedDate() {},
  selectRegion() {},
};

vm.createContext(context);
vm.runInContext(html.slice(start, closeEnd), context);
const wave3Start = html.indexOf("var hotspotHistory = null;");
const wave3End = html.indexOf("hotspotHistory = hotspotHistoryPayload;", wave3Start);
assert(wave3Start >= 0 && wave3End > wave3Start, "v2 Wave 3 JS helper block missing from index.html");
vm.runInContext(html.slice(wave3Start, wave3End), context);
const adminBoundaries = JSON.parse(fs.readFileSync("data/admin-boundaries.geojson", "utf8"));
context.adminIndex = adminIndex;
context.sourcesManifest = sourcesManifest;
context.hotspotHistory = JSON.parse(fs.readFileSync("data/hotspots/history.json", "utf8"));
context.indexAdminBoundaries(adminBoundaries);

// Extract firmsForView() from index.html so we test the actual patched map filter function
const firmsFnStart = html.indexOf("function firmsForView() {");
const firmsFnEnd = html.indexOf("function refreshAdminBoundaryHighlight()", firmsFnStart);
assert(firmsFnStart >= 0 && firmsFnEnd > firmsFnStart, "firmsForView block missing from index.html");
context.firms = JSON.parse(fs.readFileSync("data/hotspots/kalimantan/2026-08-27.json", "utf8")).points;
context.normalizePlatform = (p) => p.platform || "";
vm.runInContext(html.slice(firmsFnStart, firmsFnEnd), context);

// 1. Verify BPS code & authoritative province/kabupaten hierarchy in JS (Fix #4)
assert.deepStrictEqual(
  Array.from(context.parseRecordProvinces({ provinceCode: "64" })),
  ["Kalimantan Timur"]
);
assert.deepStrictEqual(
  Array.from(context.parseRecordProvinces({ province: "KALIMANTAN SELATAN, KALIMANTAN TIMUR" })),
  ["Kalimantan Selatan", "Kalimantan Timur"]
);
assert.deepStrictEqual(
  Array.from(context.parseRecordProvinces({ province: "Kalimantan" })),
  []
);
assert.strictEqual(context.resolveKabupatenProvinceJs("Tabalong"), "Kalimantan Selatan");
assert.strictEqual(context.resolveKabupatenProvinceJs("Paser"), "Kalimantan Timur");
assert.strictEqual(context.resolveKabupatenProvinceJs("Kutai Timur"), "Kalimantan Timur");

// Verify regency and city indexing separation and uniqueness (Review finding #1 & #2)
assert.strictEqual(context.adminBoundaryByKab["Bekasi"].bpsCode, "3216");
assert.strictEqual(context.adminBoundaryByKab["Kota Bekasi"].bpsCode, "3275");
assert.strictEqual(context.adminBoundaryByKab["Kabupaten Bekasi"].bpsCode, "3216");
assert.strictEqual(context.adminBoundaryByKab["3216"].bpsCode, "3216");
assert.strictEqual(context.adminBoundaryByKab["3275"].bpsCode, "3275");
assert.notDeepStrictEqual(
  context.adminBoundaryByKab["Bekasi"].bbox,
  context.adminBoundaryByKab["Kota Bekasi"].bbox,
  "Kabupaten Bekasi and Kota Bekasi must have distinct bounding boxes"
);

// Verify Bogor regency vs city separation
assert.strictEqual(context.adminBoundaryByKab["Bogor"].bpsCode, "3201");
assert.strictEqual(context.adminBoundaryByKab["Kota Bogor"].bpsCode, "3271");
assert.strictEqual(context.adminBoundaryByKab["Kabupaten Bogor"].bpsCode, "3201");

// Verify pointInBoundaryGeometry consistency on ground truth coordinates (Review finding #2)
// Cikarang (Kabupaten Bekasi): 107.15, -6.36
assert.strictEqual(context.pointInBoundaryGeometry(107.15, -6.36, context.adminBoundaryByKab["Bekasi"]), true);
assert.strictEqual(context.pointInBoundaryGeometry(107.15, -6.36, context.adminBoundaryByKab["Kota Bekasi"]), false);

// Bekasi City Center (Kota Bekasi): 106.99, -6.24
assert.strictEqual(context.pointInBoundaryGeometry(106.99, -6.24, context.adminBoundaryByKab["Bekasi"]), false);
assert.strictEqual(context.pointInBoundaryGeometry(106.99, -6.24, context.adminBoundaryByKab["Kota Bekasi"]), true);

// Verify lazy loading function exists (Review finding #3)
assert.strictEqual(typeof context.ensureAdminBoundariesLoaded, "function");

// 2. Verify runtime freshness evaluation against current UTC time on page load (Fix #2)
const syncMs = Date.parse((context.hotspotHistory.freshness && context.hotspotHistory.freshness.lastSuccessfulSync) || "2026-08-28T05:24:46Z");
const freshEval = context.evaluateFirmsFreshnessRuntime(syncMs + 5 * 60 * 1000);
assert.strictEqual(freshEval.state, "fresh");
assert.strictEqual(freshEval.lastKnownGood, false);

context.renderOverviewKpisAndWidgets();
assert.ok(getEl("kpi-hotspots-val").textContent.includes("67.478"), "expected national 4-day FIRMS count");
assert.strictEqual(getEl("kpi-hotspots-badge").textContent, "FRESH · NRT");
assert.ok(getEl("kpi-concessions-val").textContent.includes("7.265"), "expected national deduplicated concession count");

// Simulate page load hours/days later without a new sync -> must re-evaluate as DATA LAMA
const staleEval = context.evaluateFirmsFreshnessRuntime(syncMs + 50 * 3600 * 1000);
assert.strictEqual(staleEval.state, "stale");
assert.strictEqual(staleEval.lastKnownGood, true);
context.renderOverviewKpisAndWidgets();
assert.strictEqual(getEl("kpi-hotspots-badge").textContent, "DATA LAMA");
// Restore fresh evaluation for subsequent assertions
context.evaluateFirmsFreshnessRuntime(syncMs + 5 * 60 * 1000);

// 3. Verify geographic filters (province & kabupaten) filter FIRMS map points and synchronize KPIs & charts (Fix #3)
context.state.region = "kalimantan";
context.state.prov = "";
context.state.kab = "";
const allKalMapPts = context.firmsForView();
assert.strictEqual(allKalMapPts.length, 12442, "unfiltered Kalimantan 2026-08-27 shard has 12,442 points");

context.state.prov = "Kalimantan Timur";
const kaltimMapPts = context.firmsForView();
assert.ok(kaltimMapPts.length > 0 && kaltimMapPts.length < allKalMapPts.length, "province filter must spatially subset FIRMS map points");
assert.strictEqual(kaltimMapPts.length, 1078, "expected 1078 FIRMS points inside Kalimantan Timur on 2026-08-27");

context.renderOverviewKpisAndWidgets();
assert.strictEqual(
  getEl("kpi-hotspots-val").textContent,
  (3050).toLocaleString("id-ID") + " deteksi / 4 hari",
  "filtering by Kalimantan Timur must synchronize KPI to Kalimantan Timur 4-day total (3.050)"
);
assert.ok(
  getEl("kpi-hotspots-meta").textContent.includes("1.078") || getEl("kpi-hotspots-meta").textContent.includes("1078"),
  "KPI meta must show 1078 detections on active date 2026-08-27 for Kalimantan Timur"
);
assert.ok(
  getEl("kpi-dossiers-val").textContent.includes("3 dossier"),
  "Kalimantan Timur has 3 curated dossiers (kideco, kpc, kiani)"
);

// Narrow further to Kabupaten Kutai Timur
context.state.kab = "Kutai Timur";
const kutimMapPts = context.firmsForView();
assert.ok(kutimMapPts.length > 0 && kutimMapPts.length < kaltimMapPts.length, "kabupaten filter must further subset province FIRMS points");
assert.strictEqual(kutimMapPts.length, 296, "expected 296 FIRMS points inside Kutai Timur on 2026-08-27");
context.renderOverviewKpisAndWidgets();
assert.strictEqual(
  getEl("kpi-hotspots-val").textContent,
  (563).toLocaleString("id-ID") + " deteksi / 4 hari",
  "filtering by Kutai Timur must synchronize KPI to Kutai Timur 4-day total (563)"
);

// Hierarchy mismatch (Kalimantan Barat + Kutai Timur) -> 0 map points
context.state.prov = "Kalimantan Barat";
context.state.kab = "Kutai Timur";
assert.strictEqual(context.firmsForView().length, 0, "mismatched province and kabupaten must return 0 map points");

// 4. Verify non-Kalimantan region sets Dossiers KPI to DATA UNAVAILABLE (not 0) and WALHI uses CURATED · INVESTIGATIVE (Fix #7)
context.state.region = "sumatra";
context.state.prov = "";
context.state.kab = "";
context.renderOverviewKpisAndWidgets();
assert.strictEqual(
  getEl("kpi-dossiers-val").textContent,
  "DATA UNAVAILABLE",
  "non-Kalimantan region must mark curated dossiers as DATA UNAVAILABLE, not 0"
);
const walhiCardHtml = context.renderMetricEnvelopeHtml(sourcesManifest.metrics["walhi-dossiers"]);
assert.ok(walhiCardHtml.includes("CURATED · INVESTIGATIVE"), "WALHI dossier envelope must render CURATED · INVESTIGATIVE badge");
assert.ok(walhiCardHtml.includes("Availability"), "envelope HTML must display separated Availability row");
assert.ok(walhiCardHtml.includes("Provenance"), "envelope HTML must display separated Provenance row");
assert.ok(walhiCardHtml.includes("Verification"), "envelope HTML must display separated Verification row");

// 5. Verify URL query serialization
context.state.view = "concessions";
context.state.region = "kalimantan";
context.state.prov = "Kalimantan Timur";
context.state.kab = "Kutai Timur";
context.syncUrlQuery();
assert.ok(context.window.history.lastUrl.includes("view=concessions"));
assert.ok(context.window.history.lastUrl.includes("region=kalimantan"));
assert.ok(context.window.history.lastUrl.includes("prov=Kalimantan+Timur"));
assert.ok(context.window.history.lastUrl.includes("kab=Kutai+Timur"));

// 6. Verify Wave 2 Lightweight Concession Metadata Index, lazy geometry loading, and contextual Inspector (Fix #5, #12, #13, #14)
const wave2Start = html.indexOf("var unifiedConcessionCache = {};");
const wave2End = html.indexOf("function applyStaticPayload(payload) {");
assert(wave2Start >= 0 && wave2End > wave2Start, "v2 Wave 2 JS helper block missing from index.html");
const wave2Code = html.slice(wave2Start, wave2End);

context.elInsp = getEl("inspector");
context.elDossierCount = getEl("dossier-count");
context.elSheetLabel = getEl("explorer-sheet-label");
context.elList = getEl("obj-list");
context.walhi = kalDossier.walhiSummary;
context.boundaryById = {};
context.boundaryGeometryDistanceKm = () => 999;
context.renderSourceLinks = () => "Kompas.id";
context.renderSources = () => "<ul><li>Kompas.id</li></ul>";
context.openMobileInspector = () => {};
context.closeMobileInspector = () => {};
context.renderList = () => {};
let geoJsonFetchCount = 0;
const kalIndex = JSON.parse(fs.readFileSync("data/concessions/kalimantan/inventory/index.json", "utf8"));
const kalMining = JSON.parse(fs.readFileSync("data/concessions/kalimantan/inventory/mining.geojson", "utf8"));
context.loadJson = (url) => {
  if (url.endsWith("index.json")) {
    return Promise.resolve(JSON.parse(JSON.stringify(kalIndex)));
  }
  if (url.endsWith(".geojson")) {
    geoJsonFetchCount += 1;
    return Promise.resolve(kalMining);
  }
  return Promise.resolve(null);
};
context.loadConcessionInventoryData = (layerObj) => context.loadJson(layerObj.url);

vm.runInContext(wave2Code, context);

// Populate viewModelById from lightweight index.json without fetching any .geojson layer (Fix #5)
kalIndex.rows.forEach((row) => {
  context.viewModelById[row.viewModelId] = row;
});
kalIndex.geometryLoaded = false;
context.unifiedConcessionCache["kalimantan"] = kalIndex;
assert.strictEqual(kalIndex.stats.rawInventoryCount, 3053);
// Dossier counts derive from the curated data so adding a dossier needs no test edit.
const curatedDossierCount = JSON.parse(
  fs.readFileSync("data/dossiers/kalimantan.json", "utf8")
).dossiers.length;
assert.strictEqual(kalIndex.stats.totalDossierCount, curatedDossierCount);
assert.strictEqual(
  kalIndex.stats.matchedDossierCount + kalIndex.stats.unmatchedDossierOnlyCount,
  curatedDossierCount
);
assert.strictEqual(geoJsonFetchCount, 0, "loading list view models from index.json must not fetch full GeoJSON layers");

// Generic inventory row has no loaded polygon features initially and must NOT render Investigation tab
const genericVm = kalIndex.rows.find(
  (r) => !r.hasInvestigativeDossier && Array.isArray(r.layerUrls) && r.layerUrls.some((u) => u.endsWith("mining.geojson"))
);
assert(genericVm, "expected at least one generic mining inventory row");
assert.strictEqual(context.featureByViewModelId[genericVm.viewModelId], undefined, "index-backed row must start without loaded polygon geometry");
context.state.prov = "";
context.state.kab = "";
context.state.search = "KIDECO";
context.state.concessionPage = 1;
context.showUnifiedConcessionDetail(genericVm.viewModelId, "summary");
assert.ok(context.elInsp.innerHTML.includes('id="insp-tab-summary"'));
assert.ok(context.elInsp.innerHTML.includes('id="insp-tab-map"'));
assert.ok(!context.elInsp.innerHTML.includes('id="insp-tab-investigation"'), "generic inventory row must never expose Investigation tab");
assert.strictEqual(geoJsonFetchCount, 0, "opening summary tab must not fetch full GeoJSON layer");

// Lazy-load geometry on demand for genericVm
context.ensureConcessionGeometryForRow(genericVm).then((loadedFeatures) => {
  assert.strictEqual(geoJsonFetchCount, 1, "ensureConcessionGeometryForRow must lazily fetch the specific GeoJSON layer once");
  assert.ok(Array.isArray(loadedFeatures) && loadedFeatures.length > 0 && loadedFeatures[0].geometry, "polygon geometry must be attached after lazy load");
});

// Dossier-linked row MUST render Investigation tab and preserve search/filter state
const kidecoVm = kalIndex.rows.find((r) => r.linkedDossierId === "kideco");
assert(kidecoVm, "expected kideco matched row");
context.showUnifiedConcessionDetail(kidecoVm.viewModelId, "investigation");
assert.ok(context.elInsp.innerHTML.includes('id="insp-tab-investigation"'));
assert.ok(context.elInsp.innerHTML.includes('id="insp-pane-investigation"'));
assert.strictEqual(context.state.search, "KIDECO", "search filter must be preserved across inspector navigation");

// 7. Verify Wave 3 reusable time-series chart, province/kabupaten series, & consecutive DoD guard (Fix #3, #6, #16, #17, #18)
context.state.region = "indonesia";
context.state.prov = "";
context.state.kab = "";
context.state.tsMetric = "firms-hotspots";
context.state.tsAggMode = "incremental";
context.state.tsTimezone = "UTC";

const utcDaily = context.hotspotHistory.utcDaily;
const expectedUtcSpan = Math.round((Date.parse(utcDaily[utcDaily.length - 1].date + "T00:00:00Z") - Date.parse(utcDaily[0].date + "T00:00:00Z")) / 86400000) + 1;
const tsUtc = context.buildTypedTimeSeriesForView("firms-hotspots");
assert.strictEqual(tsUtc.metricId, "firms-hotspots");
assert.strictEqual(tsUtc.granularity, "day");
assert.strictEqual(tsUtc.points.length, expectedUtcSpan);
assert.strictEqual(tsUtc.points[tsUtc.points.length - 1].status, utcDaily[utcDaily.length - 1].completeness);

const chartWrap = getEl("overview-trend-svg");
context.renderReusableTimeSeriesChart(chartWrap, tsUtc);
assert.ok(getEl("ts-delta-strip").innerHTML.length > 0, "expected delta strip content");
if (utcDaily[utcDaily.length - 1].completeness === "partial") {
  assert.ok(chartWrap.innerHTML.includes("PARTIAL DAY"), "expected partial-day marker on latest bar");
}

// Province & kabupaten time-series support (Fix #3)
context.state.region = "kalimantan";
context.state.prov = "Kalimantan Timur";
context.state.kab = "";
const tsProv = context.buildTypedTimeSeriesForView("firms-hotspots");
const expectedKaltimTotal = utcDaily.reduce((acc, d) => acc + ((d.byProvince && d.byProvince["Kalimantan Timur"] && d.byProvince["Kalimantan Timur"].count) || 0), 0);
assert.strictEqual(tsProv.coverage.completeness, "partial");
assert.strictEqual(tsProv.points.length, expectedUtcSpan);
assert.strictEqual(tsProv.points.reduce((acc, p) => acc + (p.value || 0), 0), expectedKaltimTotal);
assert.ok(expectedKaltimTotal >= 3050, "expected Kalimantan Timur total >= historical 3050");

context.state.kab = "Kutai Timur";
const tsKab = context.buildTypedTimeSeriesForView("firms-hotspots");
const expectedKutimTotal = utcDaily.reduce((acc, d) => acc + ((d.byKabupaten && d.byKabupaten["Kutai Timur"] && d.byKabupaten["Kutai Timur"].count) || 0), 0);
assert.strictEqual(tsKab.points.length, expectedUtcSpan);
assert.strictEqual(tsKab.points.reduce((acc, p) => acc + (p.value || 0), 0), expectedKutimTotal);
assert.ok(expectedKutimTotal >= 563, "expected Kutai Timur total >= historical 563");

// Combined platform and confidence filter synergy (Issue #5)
context.state.region = "kalimantan";
context.state.prov = "Kalimantan Timur";
context.state.kab = "";
context.state.platform = "NOAA-20";
context.state.conf = "nominal";
const combinedMapPts = context.firmsForView();
const combinedKpiCount = context.scopeHotspotCountForDate(context.currentDate());
assert.strictEqual(
  combinedMapPts.length,
  combinedKpiCount,
  "map points and scopeHotspotCountForDate must match when both platform and confidence filters are active"
);
assert.ok(
  combinedMapPts.length > 0 && combinedMapPts.length < 1078,
  "combined NOAA-20 + nominal filter must strictly subset total detections"
);
const combinedHistoricalKpi = context.scopeHotspotCountForDate("2026-08-26");
assert.strictEqual(
  combinedHistoricalKpi,
  235,
  "historical date scopeHotspotCountForDate must match byPlatformConfidence[NOAA-20|nominal]"
);
context.state.platform = "";
context.state.conf = "";

// Non-consecutive date gap guard in JS (Fix #6)
assert.strictEqual(context.areDatesConsecutiveJs("2026-08-25", "2026-08-26"), true);
assert.strictEqual(context.areDatesConsecutiveJs("2026-08-24", "2026-08-26"), false);

// Switch to WIB timezone -> WIB days span first to last WIB date
context.state.region = "indonesia";
context.state.prov = "";
context.state.kab = "";
context.state.tsTimezone = "Asia/Jakarta";
const tsWib = context.buildTypedTimeSeriesForView("firms-hotspots");
const wibFirstMs = Date.parse(context.hotspotHistory.wibDaily[0].date + "T00:00:00Z");
const wibLastDate = context.hotspotHistory.wibDaily[context.hotspotHistory.wibDaily.length - 1].date;
const wibLastMs = Date.parse(wibLastDate + "T00:00:00Z");
const expectedWibSpan = Math.round((wibLastMs - wibFirstMs) / 86400000) + 1;
assert.strictEqual(tsWib.points.length, expectedWibSpan);
assert.strictEqual(tsWib.points[tsWib.points.length - 1].label, wibLastDate);

// Switch to burned-area -> explicit DATA UNAVAILABLE state, never fake zeros
context.state.tsMetric = "burned-area";
const tsBurned = context.buildTypedTimeSeriesForView("burned-area");
context.renderReusableTimeSeriesChart(chartWrap, tsBurned);
assert.ok(chartWrap.innerHTML.includes("DATA UNAVAILABLE"));

console.log("v2 frontend runtime tests passed");

