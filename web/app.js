import { groupApplicationsByStatus, getApplicationStatus } from "./status.js";
import { state } from "./state.js";
import { setupAccount, openAccountHome, renderAccount } from "./account.js";
import { applicantCategoryText, roundContext, t } from "./strings.js";
import { translateTracker } from "./i18n.js";
import {
  icsEventLines,
  makeCalendarMenu,
  applicationRound,
} from "./calendar-export.js";
import {
  initAuth,
  loadInitialFavorites,
  openAuthPanel,
  setFavorite,
  setupAuthPanel,
  updateAuthUi,
} from "./auth.js";
import {
  makeReviewButton,
  setupReviewPanel,
  updateReviewAuthState,
} from "./review.js";
import { makeElement, makeLink, parseDate } from "./dom.js";
import {
  appendDeadlineDivider,
  bindBoardControls,
  boardDateFormatter,
  createSchoolPagination,
  createTrackerTable,
  formatRank,
  makeCell,
  makeSchoolDisplay,
  makeSchoolGroupSummary,
  paginateSchools,
  universityCountText,
  updateBoardControls,
  windowCountText,
} from "./tracker-table.js";
import {
  deadlineDaysRemaining,
  formatCutoffTime,
  formatDeadlineDate,
} from "./deadline-semantics.js";
import {
  canonicalIntake,
  compareIntakes,
  deadlineIntakeLabel,
  intakeLabel,
  windowIntakeLabel,
} from "./intake-filter.js";
import {
  countryLabel,
  programmeLabel,
  programmeSearchText,
  regionLabel,
  roundLabel,
  schoolLabels,
  setProgrammeTranslations,
} from "./localization.js";
import { needsManualCheck } from "./exception-status.js";
import {
  createRankingIndex,
  filterRecordsToRanking,
} from "./ranking-filter.js";
import {
  searchWithoutDeepLinkAction,
  universityDeepLink,
} from "./university-deep-link.js";
import {
  groupEquivalentWindows,
  groupSchoolSummaries,
  groupWindowRecordsForDisplay,
  schoolDateRange,
} from "./window-grouping.js";
import {
  groupRecordsByProvenance,
  isPredictedRecord,
  isRecurringPolicyRecord,
  recordProvenance,
} from "./window-provenance.js";
import {
  decodeProgrammeIndex,
  decodeProgrammeSearch,
  decodeRecordBundle,
  unpackHomeBoard,
  unpackSearchBoard,
  unpackTrackerIndex,
} from "./frontend-data.js";
import {
  additionalProgrammes,
  findProgrammes,
  indexProgrammes,
  schoolText,
  windowSearchText,
} from "./programme-search.js";
import {
  ensureTurnstileWidget,
  resetTurnstileWidget,
  turnstileToken,
} from "./turnstile.js";

const recordSearchTextCache = new Map();
const recordIntakeCache = new WeakMap();
let selectedRankingCache = null;
let programmeTranslationsPromise = null;
let programmeCataloguePromise = null;
let catalogueSchool = "";
let cataloguePart = "";
let catalogueLoading = false;
let programmeIndex = new Map();
let deadlineIndex = new Map();
let pausedProgrammeIds = new Set();
let programmeTextCache = new WeakMap();
let programmeLookup = null;
let catalogueExpandedFor = "";
const cataloguePageSizes = new Map();
let reviewedDeadlinePromise = null;
let deadlinePart = "";
let deadlineFilters = null;
let deadlineFilterRequest;
let searchBoard;
let inputSlice;
let inputLabels;
let homeBoard;
let homeRequest;
const homeSchools = new Map();
let inputPart = "";
let controlsRequest;
let fullBoardRequest;
let viewRequest = 0;
let trackerReady = false;
let statusTimer;
let nextStatusChange = 0;
const recordDetailPromises = new Map();
const LIVE_RANKINGS = new Set(["qs", "the", "arwu"]);

async function readJsonResponse(path, signal, onHeaders) {
  const response = await fetch(path, { signal });
  if (!response.ok) throw new Error(`${path}: HTTP ${response.status}`);
  onHeaders?.();
  return response.json();
}

// Bound startup and partitioned searches, including stalled response bodies.
// Other user-triggered downloads keep their normal lifetime.
async function fetchRequiredJson(
  path,
  headerTimeout = trackerReady ? 0 : 12000,
) {
  if (!headerTimeout) return readJsonResponse(path);
  const controller = new AbortController();
  let timer;
  let onHeaders;
  const deadline = new Promise((_, reject) => {
    const expire = () => {
      reject(new DOMException(`${path}: timed out`, "TimeoutError"));
      controller.abort();
    };
    timer = setTimeout(expire, headerTimeout);
    // A slow transfer that has started should be allowed to finish instead
    // of re-downloading the board on a low-bandwidth connection.
    onHeaders = () => {
      if (controller.signal.aborted) return;
      clearTimeout(timer);
      timer = setTimeout(expire, 12000);
    };
  });
  try {
    return await Promise.race([
      readJsonResponse(path, controller.signal, onHeaders),
      deadline,
    ]);
  } finally {
    clearTimeout(timer);
  }
}

function useTranslations(payload) {
  inputLabels = null;
  setProgrammeTranslations(payload);
  recordSearchTextCache.clear();
  programmeTextCache = new WeakMap();
  programmeLookup = null;
}

const decodedWindows = new WeakMap();
function searchRows(windows, part, universities) {
  if (
    windows?.part !== part ||
    !windows.labels ||
    !Array.isArray(windows.records?.rows) ||
    windows.records.rows.length !== windows.count
  )
    throw new Error("Incomplete search windows");
  const cached = decodedWindows.get(windows);
  if (cached?.universities === universities) return cached.rows;
  const rows = decodeRecordBundle(windows.records, universities);
  decodedWindows.set(windows, { universities, rows });
  return rows;
}

async function fetchSearchPart(part) {
  const path = "./data/" + part + ".json";
  try {
    return await fetchRequiredJson(path, 4000);
  } catch (error) {
    // A prefetch can outlive its query. Only retry an active match, never
    // a speculative prefix, an abandoned query, or an invalid response.
    const query = document.getElementById("hero-search-input").value;
    if (
      error.name !== "TimeoutError" ||
      window.gradwindowSearchPart?.(query, part) !== part
    )
      throw error;
    return fetchRequiredJson(path + "?retry=1", 4000);
  }
}

// Each entry serves both the programme lookup and dated matches. Promote
// a hit so a frequently repeated search survives one-off queries.
const searchFiles = new Map();
function searchFile(part) {
  const cached = searchFiles.get(part);
  if (cached) {
    searchFiles.delete(part);
    searchFiles.set(part, cached);
    return cached;
  }
  const request = fetchSearchPart(part)
    .then((file) => {
      if (
        file.part !== part ||
        !Array.isArray(file.deadlines) ||
        file.deadlineCount !== file.deadlines.length
      )
        throw new Error("Invalid search partition");
      return file;
    })
    .catch((error) => {
      if (searchFiles.get(part) === request) searchFiles.delete(part);
      throw error;
    });
  if (searchFiles.size >= 8)
    searchFiles.delete(searchFiles.keys().next().value);
  searchFiles.set(part, request);
  return request;
}

function searchControls() {
  return (controlsRequest ??= fetchRequiredJson(
    "./data/search-controls.json",
  ).catch((error) => {
    controlsRequest = null;
    throw error;
  }));
}

function canWarmSearch() {
  const connection = navigator.connection;
  return (
    !document.hidden &&
    !connection?.saveData &&
    !["slow-2g", "2g", "3g"].includes(connection?.effectiveType)
  );
}

// Only the current ranking's names are needed. Give input priority, even
// when the browser offers enough idle time to finish the entire directory.
function warmSchoolNames() {
  if (
    !window.requestIdleCallback ||
    !canWarmSearch() ||
    location.search ||
    location.hash
  )
    return;
  const schools = selectedDirectoryUniversities();
  let offset = 0;
  function batch(deadline) {
    if (
      !canWarmSearch() ||
      document.getElementById("hero-search-input").value ||
      schools !== selectedDirectoryUniversities()
    )
      return;
    const end = Math.min(offset + 40, schools.length);
    while (offset < end && deadline.timeRemaining() > 2)
      schoolText(schools[offset++]);
    if (offset < schools.length) window.requestIdleCallback(batch);
  }
  window.requestIdleCallback(batch);
}

function warmSchoolSearch(value) {
  if (
    !canWarmSearch() ||
    state.closedLoaded ||
    state.selectedUniversityId ||
    state.status === "deadlines"
  )
    return;
  const part = window.gradwindowSearchHints?.[value.toLowerCase()];
  const path = part && window.gradwindowSearchWindows?.(part);
  if (path) {
    // This hint never selects a school or commits the query. A later input
    // still goes through the normal matching and recovery paths.
    const request = searchFile(part);
    request
      .then((payload) => {
        // A compressed hint can still expand to many rows. Keep these
        // out of the idle path, and never initiate a fallback download.
        if (!(payload.count <= 256 && payload.windows?.count <= 256)) return;
        window.requestIdleCallback?.((deadline) => {
          if (
            deadline.timeRemaining() < 5 ||
            !canWarmSearch() ||
            searchFiles.get(part) !== request ||
            document.getElementById("hero-search-input").value !== value
          )
            return;
          try {
            decodeSearchCatalogue(payload, part);
            searchRows(payload.windows, part, state.universities);
          } catch {
            // A damaged hint must not poison the next real search.
            searchFiles.delete(part);
          }
        });
      })
      .catch(() => {});
  }
}

async function loadInitialIndex(officialOnly) {
  const { homeVersion, snapshotDate } = document.documentElement.dataset;
  if (!officialOnly && /^[a-f0-9]{12}$/.test(homeVersion)) {
    try {
      const pending = window.gradwindowHomeRequest;
      delete window.gradwindowHomeRequest;
      const payload = await pending;
      if (!payload) throw new Error("Home board unavailable");
      const home = unpackHomeBoard(payload, homeVersion, snapshotDate);
      if (state.language === "zh")
        useTranslations({ translations: home.labels });
      if (home.controls) controlsRequest = Promise.resolve(home.controls);
      homeBoard = home;
      return home.board;
    } catch (error) {
      console.warn("Retrying with the public board", error);
      return loadTrackerIndex(false, { skipPacked: true });
    }
  }
  const part = document.documentElement.dataset.searchPart;
  const query = new URLSearchParams(location.search).get("q") || "";
  const path = part && window.gradwindowSearchWindows?.(part);
  if (path && !officialOnly && window.gradwindowSearchPart(query) === part) {
    try {
      const [board, { windows }] = await Promise.all([
        fetchRequiredJson("./data/search-board.json").then(unpackSearchBoard),
        searchFile(part),
      ]);
      if (
        !board.prefix ||
        !part.startsWith(board.prefix) ||
        !Array.isArray(board.options) ||
        !Array.isArray(board.universities)
      )
        throw new Error("Incomplete search index");
      const rows = searchRows(windows, part, board.universities);
      if (Array.isArray(board.deadlineFilters))
        deadlineFilterRequest = Promise.resolve(board.deadlineFilters);
      const translated =
        state.language === "zh" || /\p{Script=Han}/u.test(query);
      if (translated) useTranslations({ translations: windows.labels });
      searchBoard = {
        options: board.options,
        part,
        translated,
        labels: windows.labels,
      };
      return { ...board, rows };
    } catch (error) {
      console.warn("Retrying with the complete tracker", error);
    }
  }
  return loadTrackerIndex(officialOnly);
}

// Keep the partial index out of state.data. Exports, history, favorites and
// individual round actions must only ever see complete records.
function ensureHomeDetails() {
  if (!homeBoard) return Promise.resolve();
  function checkedIndex(index) {
    if (
      index.universities.length !== state.universities.length ||
      index.universities.some((u, i) => u.id !== state.universities[i].id)
    )
      throw new Error("University directory changed during loading");
    const rows = decodeRecordBundle(index.records, index.universities);
    if (
      rows.length !== homeBoard.rows.length ||
      rows.some((r, i) => {
        const summary = homeBoard.rows[i];
        return (
          r.universityId !== summary.universityId ||
          r.applicationUrl !== summary.applicationUrl ||
          (summary.id && r.id !== summary.id) ||
          r.opensAt !== summary.opensAt ||
          r.closesAt !== summary.closesAt ||
          r.dataStatus !== summary.dataStatus ||
          r.trustStatus !== summary.trustStatus ||
          r.cutoffTime !== summary.cutoffTime ||
          r.deadlineSemantics !== summary.deadlineSemantics
        );
      })
    )
      throw new Error("Board changed during loading");
    return { ...index, rows };
  }
  return (homeRequest ??= loadTrackerIndex(false, { validate: checkedIndex })
    .then(({ rows }) => {
      state.data = rows;
      homeBoard = null;
      if (trackerReady) {
        refreshFilterOptions();
        scheduleStatusChange();
      }
    })
    .finally(() => {
      homeRequest = null;
    }));
}

function applyHomeLabels() {
  const labels = activeInputSlice() && inputSlice.labels;
  useTranslations({
    translations: labels
      ? { ...homeBoard.labels, ...labels }
      : homeBoard.labels,
  });
  if (labels) inputLabels = labels;
}

function loadHomeSchool(id) {
  if (homeRequest) return homeRequest;
  if (homeSchools.has(id)) return homeSchools.get(id);
  const home = homeBoard;
  const { index, slots } = home.positions.get(id);
  const request = fetchRequiredJson(
    `./data/home/${home.version}-${index}.json`,
    4000,
  )
    .then((file) => {
      if (homeBoard !== home) return;
      const details = home.decode(file, id);
      const rows = home.rows.slice();
      slots.forEach((i, n) => {
        rows[i] = details[n];
      });
      home.rows = rows;
      state.data = state.data
        .filter((r) => r.universityId !== id)
        .concat(details);
      Object.assign(home.labels, file.labels);
      if (
        !programmeTranslationsPromise &&
        (state.language === "zh" || inputLabels)
      )
        applyHomeLabels();
    })
    .catch((error) => {
      console.warn("Retrying school with the complete tracker", error);
      return ensureHomeDetails();
    })
    .finally(() => homeSchools.delete(id));
  homeSchools.set(id, request);
  return request;
}

// A cutoff or local midnight can turn a collapsed group into a singleton.
// Check the actual visible groups before replacing the previous table.
function missingHomeDetails(groups) {
  const ids = new Set();
  for (const { schools } of groups) {
    for (const { key, collapsible, records, universityId } of schools) {
      if (collapsible && !state.expandedUniversityGroups.has(key)) continue;
      if (records.some((row) => !row.id)) ids.add(universityId);
    }
  }
  if (ids.size > 1) return ensureHomeDetails();
  if (ids.size) return loadHomeSchool(ids.values().next().value);
}

let pendingHomeRender;
async function renderWithDetails(request) {
  if (pendingHomeRender === request) return;
  const container = document.getElementById("application-groups");
  const notice = document.getElementById("tracker-load-error");
  const view = viewRequest;
  notice.hidden = true;
  pendingHomeRender = request;
  container.setAttribute("aria-busy", "true");
  try {
    await request;
  } catch (error) {
    if (pendingHomeRender === request && view === viewRequest) {
      console.warn("Could not load school details", error);
      const retry = makeElement("button", {
        text: state.language === "zh" ? "重试" : "Retry",
      });
      retry.type = "button";
      retry.addEventListener("click", render, { once: true });
      notice.replaceChildren(t("loadFailed") + " ", retry);
      notice.hidden = false;
    }
    return;
  } finally {
    if (pendingHomeRender === request) container.removeAttribute("aria-busy");
  }
  if (pendingHomeRender === request) render();
}

// Versioned public files reuse the HTTP cache. Check for a newer build on
// return, without interrupting a search or replacing unsaved filter state.
function watchHomeVersion(version) {
  let lastCheck = Date.now();
  const button = document.getElementById("board-update");
  button.addEventListener("click", () => location.reload());
  async function check() {
    if (document.hidden || !button.hidden) return;
    lastCheck = Date.now();
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), 4000);
    try {
      const response = await fetch("./data/home-version.json", {
        cache: "no-cache",
        signal: controller.signal,
      });
      if (!response.ok) return;
      const current = await response.json();
      if (
        /^[a-f0-9]{12}$/.test(current.version) &&
        current.version !== version
      ) {
        button.textContent =
          state.language === "zh"
            ? "申请数据已更新，刷新查看"
            : "Application data updated. Refresh to view";
        button.hidden = false;
      }
    } catch {
      // An unavailable version check must never invalidate a working board.
    } finally {
      clearTimeout(timer);
    }
  }
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) check();
  });
  document.addEventListener("visibilitychange", () => {
    if (Date.now() - lastCheck >= 600000) check();
  });
  if (performance.getEntriesByType("navigation")[0]?.transferSize === 0)
    setTimeout(check, 1000);
}

// A deep link includes active AND archived matches. Replace the subset
// atomically when clearing the query, accessing favorites or exporting.
function ensureFullBoard() {
  if (!searchBoard) return Promise.resolve();
  if (!fullBoardRequest) {
    fullBoardRequest = Promise.all([
      loadTrackerIndex(false),
      fetchRequiredJson("./data/frontend-closed.json"),
      searchBoard.translated &&
        state.language !== "zh" &&
        ensureProgrammeTranslations(),
    ])
      .then(([index, history]) => {
        if (
          index.universities.length !== state.universities.length ||
          index.universities.some(
            (school, i) => school.id !== state.universities[i].id,
          )
        )
          throw new Error("University directory changed during search");
        const rows = decodeRecordBundle(index.records, index.universities);
        state.data = rows.concat(
          decodeRecordBundle(history.records, index.universities),
        );
        state.closedLoaded = true;
        state.supplementLoaded = true;
        searchBoard = null;
        refreshFilterOptions();
        scheduleStatusChange();
      })
      .finally(() => {
        fullBoardRequest = null;
      });
  }
  return fullBoardRequest;
}

async function loadTrackerIndex(
  officialOnly,
  { skipPacked = false, validate } = {},
) {
  const chinese = state.language === "zh";
  if (!officialOnly && !skipPacked) {
    try {
      const { index, labels, controls } = unpackTrackerIndex(
        await fetchRequiredJson(
          chinese
            ? "./data/frontend-start-zh.json"
            : "./data/frontend-start.json",
          4000,
        ),
      );
      const checked = validate ? validate(index) : index;
      if (chinese) {
        if (!labels) throw new Error("Missing Chinese board labels");
        useTranslations({ translations: labels });
        programmeTranslationsPromise = Promise.resolve();
      }
      if (controls) controlsRequest = Promise.resolve(controls);
      return checked;
    } catch (error) {
      console.warn("Retrying with the public board", error);
    }
  }
  // Validate an upgraded board before changing its translations or controls.
  if (validate) {
    const checked = validate(
      await fetchRequiredJson("./data/frontend-index.json", 4000),
    );
    if (chinese) await ensureProgrammeTranslations();
    return checked;
  }
  const dictionary = chinese && ensureProgrammeTranslations();
  // During a deployment the fallback must still work if the separate
  // dictionary is delayed. Only filtered links depend on translated terms.
  if (dictionary && !location.search) {
    dictionary.then(() => {
      if (
        trackerReady &&
        state.language === "zh" &&
        programmeTranslationsPromise
      )
        render();
    });
  }
  const [index] = await Promise.all([
    fetchRequiredJson(
      officialOnly
        ? "./data/frontend-board.json"
        : "./data/frontend-index.json",
    ),
    location.search && dictionary,
  ]);
  return index;
}

async function ensureProgrammeTranslations() {
  if (!programmeTranslationsPromise) {
    programmeTranslationsPromise = fetchRequiredJson(
      "./data/programme-translations.json",
    )
      .then(useTranslations)
      .catch((error) => {
        programmeTranslationsPromise = null;
        console.warn("Programme translations unavailable", error);
      });
  }
  await programmeTranslationsPromise;
}

// A school deep link and an expanded global result share the same file.
// The full catalogue is also shared if several schools need the fallback.
const catalogueFiles = new Map();
function catalogueFile(school) {
  if (!catalogueFiles.has(school)) {
    const path = school
      ? "catalogue/" + encodeURIComponent(school)
      : "programme-index";
    const request = fetchRequiredJson("./data/" + path + ".json")
      .then((payload) => {
        const programmes = decodeProgrammeIndex(payload);
        if (
          school &&
          (payload.universityId !== school ||
            programmes.some((p) => p.universityId !== school))
        )
          throw new Error("Unexpected school catalogue");
        return {
          programmes,
          school,
          byId: new Map(programmes.map((p) => [p.id, p])),
        };
      })
      .catch((error) => {
        catalogueFiles.delete(school);
        throw error;
      });
    catalogueFiles.set(school, request);
  }
  return catalogueFiles.get(school);
}

// Guidance may expire at midnight UTC. Only reuse decoded programmes for
// the day they were read. Language-specific matches are computed separately.
const decodedCatalogues = new WeakMap();
function decodeSearchCatalogue(payload, part) {
  const today = new Date().toISOString().slice(0, 10);
  const cached = decodedCatalogues.get(payload);
  if (cached?.today === today) return cached;
  const programmes = decodeProgrammeSearch(payload, today);
  const result = {
    today,
    programmes,
    index: indexProgrammes(programmes),
    school: "",
    part,
    deadlines: payload.deadlines,
  };
  decodedCatalogues.set(payload, result);
  return result;
}

async function fetchCatalogue(school, part) {
  if (part) {
    const request = searchFile(part);
    try {
      return decodeSearchCatalogue(await request, part);
    } catch (error) {
      if (searchFiles.get(part) === request) searchFiles.delete(part);
      console.warn("Falling back to all search candidates", error);
    }
  }
  try {
    if (school) return await catalogueFile(school);
    const payload = await fetchRequiredJson("./data/programme-search.json");
    return { programmes: decodeProgrammeSearch(payload), school: "" };
  } catch (error) {
    console.warn("Falling back to the full programme catalogue", error);
    return catalogueFile("");
  }
}

// A Chinese term entered on the English home page already has all of its
// translations in the matching windows. Keep subsequent searches consistent
// with the translated vocabulary, including when widening to the full board.
function searchTranslations(labels) {
  if (
    searchBoard ||
    (!inputLabels &&
      !(homeBoard && state.language === "zh") &&
      !/\p{Script=Han}/u.test(state.search))
  )
    return;
  if (!labels || programmeTranslationsPromise)
    return ensureProgrammeTranslations();
  if (inputLabels !== labels) {
    useTranslations({
      translations: homeBoard ? { ...homeBoard.labels, ...labels } : labels,
    });
    inputLabels = labels;
  }
}

function ensureCatalogue(
  school = state.selectedUniversityId,
  part = (!school &&
    window.gradwindowSearchPart?.(state.search, cataloguePart)) ||
    "",
  labels,
) {
  if (
    !programmeCataloguePromise ||
    (catalogueSchool && catalogueSchool !== school) ||
    (cataloguePart && cataloguePart !== part)
  ) {
    catalogueSchool = school;
    cataloguePart = part;
    catalogueLoading = true;
    const pending = fetchCatalogue(school, part)
      .then((result) => {
        if (pending !== programmeCataloguePromise) return;
        catalogueSchool = result.school;
        cataloguePart = result.part || "";
        state.programs = result.programmes;
        programmeIndex = result.index || indexProgrammes(state.programs);
        pausedProgrammeIds = new Set(
          state.programs
            .filter((p) => p.admissionStatus === "paused")
            .map((p) => p.id),
        );
        programmeLookup = null;
        return result;
      })
      .catch((error) => {
        if (pending !== programmeCataloguePromise) return;
        programmeCataloguePromise = null;
        // If broadening a school link failed, keep the selected school usable.
        if (!state.selectedUniversityId) programmeIndex = new Map();
        console.warn("Programme catalogue unavailable", error);
      })
      .finally(() => {
        if (!programmeCataloguePromise || pending === programmeCataloguePromise)
          catalogueLoading = false;
      });
    programmeCataloguePromise = pending;
  }
  return Promise.all([
    programmeCataloguePromise,
    ensureReviewedDeadlines(cataloguePart),
    searchTranslations(labels),
  ]);
}

function ensureReviewedDeadlines(part = "") {
  if (!reviewedDeadlinePromise || (deadlinePart && deadlinePart !== part)) {
    deadlinePart = part;
    const full = () => fetchRequiredJson("./data/reviewed-deadlines.json");
    const request = part
      ? Promise.all([
          programmeCataloguePromise,
          deadlineFilters ||
            (deadlineFilterRequest ??= fetchRequiredJson(
              "./data/search-deadlines.json",
            ).catch((error) => {
              deadlineFilterRequest = null;
              throw error;
            })),
        ]).then(
          ([result, filters]) => {
            if (pending !== reviewedDeadlinePromise) return;
            if (result?.part !== part || !Array.isArray(filters)) return full();
            return { deadlines: result.deadlines, filters };
          },
          () => (pending === reviewedDeadlinePromise ? full() : undefined),
        )
      : full();
    const pending = request
      .then((payload) => {
        if (pending !== reviewedDeadlinePromise) return;
        if (!Array.isArray(payload.deadlines))
          throw new Error("Missing deadlines");
        const sameFilters =
          deadlineFilters && payload.filters === deadlineFilters;
        deadlineFilters = payload.filters || null;
        if (!deadlineFilters) deadlinePart = "";
        if (payload.programmeIndex) {
          deadlineIndex = indexProgrammes(
            decodeProgrammeIndex(payload.programmeIndex),
          );
        }
        state.reviewedDeadlines = payload.deadlines || [];
        programmeLookup = null;
        if (trackerReady && !sameFilters) {
          refreshFilterOptions();
          scheduleStatusChange();
        }
      })
      .catch((error) => {
        if (pending !== reviewedDeadlinePromise) return;
        reviewedDeadlinePromise = null;
        deadlineFilters = null;
        state.reviewedDeadlines = [];
        console.warn("Reviewed deadlines unavailable", error);
      });
    reviewedDeadlinePromise = pending;
  }
  return reviewedDeadlinePromise;
}

async function ensureDeadlineView() {
  await Promise.all([
    ensureReviewedDeadlines(),
    (inputLabels ||
      (homeBoard && state.language === "zh") ||
      /\p{Script=Han}/u.test(state.search)) &&
      ensureProgrammeTranslations(),
  ]);
  // Older deadline files lack the programme search fields.
  if (!deadlineIndex.size && state.reviewedDeadlines.length)
    await ensureCatalogue("", "");
}

// Share the entire operation. Two keystrokes must never append a bundle twice.
function recordLoader(path, loadedKey) {
  let pending;
  return function load() {
    if (searchBoard) return ensureFullBoard();
    if (state[loadedKey]) return Promise.resolve();
    if (homeBoard) return ensureHomeDetails().then(load);
    if (!pending) {
      pending = fetchRequiredJson(path)
        .then(({ records }) => {
          const rows = decodeRecordBundle(records, state.universities);
          state.data = state.data.concat(rows);
          state[loadedKey] = true;
          if (trackerReady) {
            refreshFilterOptions();
            scheduleStatusChange();
          }
        })
        .catch((error) => {
          pending = null;
          throw error;
        });
    }
    return pending;
  };
}

const ensureClosedRecords = recordLoader(
  "./data/frontend-closed.json",
  "closedLoaded",
);
const ensureSupplement = recordLoader(
  "./data/frontend-supplement.json",
  "supplementLoaded",
);

function ensureSavedRecords() {
  return Promise.all([ensureClosedRecords(), ensureSupplement()]);
}

function beginViewRequest() {
  document.getElementById("tracker-load-error").hidden = true;
  document.getElementById("hero-search-form").removeAttribute("aria-busy");
  return ++viewRequest;
}

async function restoreSearchBoard(request = beginViewRequest()) {
  return (
    (await loadForInteraction(ensureFullBoard(), request)) &&
    request === viewRequest
  );
}

// A narrower term often has all of its candidates in the previous result.
// A different term can switch partitions without pulling the entire archive.
async function prepareSearch(query, request) {
  const part = window.gradwindowSearchPart(query, searchBoard.part);
  const path = window.gradwindowSearchWindows(part);
  if (!path || fullBoardRequest || state.status === "deadlines")
    return restoreSearchBoard(request);
  const changed = part !== searchBoard.part;
  if (changed) {
    try {
      const { windows } = await searchFile(part);
      if (request !== viewRequest) return false;
      if (!searchBoard || fullBoardRequest) return restoreSearchBoard(request);
      state.data = searchRows(windows, part, state.universities);
      searchBoard.part = part;
      searchBoard.labels = windows.labels;
      scheduleStatusChange();
    } catch (error) {
      if (request !== viewRequest) return false;
      console.warn("Retrying search with the complete tracker", error);
      return restoreSearchBoard(request);
    }
  }
  if (
    !programmeTranslationsPromise &&
    (changed || !searchBoard.translated) &&
    (searchBoard.translated ||
      state.language === "zh" ||
      /\p{Script=Han}/u.test(query))
  ) {
    useTranslations({ translations: searchBoard.labels });
    searchBoard.translated = true;
  }
  return true;
}

// Searches that start on the home board can use the same dated candidates
// as a shared link. Keep the home data intact for clearing, export and saved
// views. Full history remains the fallback if any file is missing or stale.
async function prepareInputSlice(part, request) {
  if (inputSlice?.part === part) return true;
  try {
    const [{ windows }, controls] = await Promise.all([
      searchFile(part),
      searchControls(),
    ]);
    if (request !== viewRequest || state.closedLoaded) return false;
    if (
      !controls.prefix ||
      !part.startsWith(controls.prefix) ||
      controls.universityIds?.length !== state.universities.length ||
      controls.universityIds.some((id, i) => id !== state.universities[i].id) ||
      !Array.isArray(controls.options) ||
      !Array.isArray(controls.deadlineFilters)
    )
      throw new Error("Incomplete search controls");
    const rows = searchRows(windows, part, state.universities);
    inputSlice = {
      part,
      rows,
      options: controls.options,
      labels: windows.labels,
    };
    deadlineFilterRequest = Promise.resolve(controls.deadlineFilters);
    scheduleStatusChange();
    return true;
  } catch (error) {
    console.warn("Retrying search with the full history", error);
    return false;
  }
}

async function loadForInteraction(request, view = viewRequest) {
  const notice = document.getElementById("tracker-load-error");
  notice.hidden = true;
  try {
    await request;
    return true;
  } catch (error) {
    if (view !== viewRequest) return false;
    notice.textContent = t("loadFailed");
    notice.hidden = false;
    console.warn("Could not load additional application windows", error);
    return false;
  }
}

async function hydrateRecordDetails(record) {
  if (record.detailsLoaded) return;
  const universityId = record.universityId;
  if (!recordDetailPromises.has(universityId)) {
    recordDetailPromises.set(
      universityId,
      fetchRequiredJson(`./data/university/${universityId}.json`).catch(
        (error) => {
          recordDetailPromises.delete(universityId);
          console.warn(`Record details unavailable for ${universityId}`, error);
          return { records: [] };
        },
      ),
    );
  }
  const payload = await recordDetailPromises.get(universityId);
  const details = (payload.records || []).find((item) => item.id === record.id);
  if (details) Object.assign(record, details);
  record.detailsLoaded = true;
}

function statusLabels() {
  return {
    all: { title: t("statusAll"), description: t("allDescription") },
    open: { title: t("openTitle"), description: t("openDescription") },
    upcoming: {
      title: t("upcomingTitle"),
      description: t("upcomingDescription"),
    },
    future: { title: t("futureTitle"), description: t("futureDescription") },
    deadlines: {
      title: t("reviewedDeadlineOnly"),
      description: t("deadlinesDescription"),
    },
    closed: { title: t("closedTitle"), description: t("closedDescription") },
    exception: {
      title: t("exceptionTitle"),
      description: t("exceptionDescription"),
    },
    unknown: {
      title: t("directoryTitle"),
      description: t("directoryDescription"),
    },
  };
}

function makeActionsCell(...children) {
  const stack = makeElement("div", { className: "application-actions" });
  stack.append(...children);
  const cell = makeCell(`${t("favorite")} / ${t("addCalendar")}`, stack);
  cell.className = "application-actions-cell";
  return cell;
}

function makeSourceCell(source) {
  const cell = makeCell(t("source"), source);
  cell.className = "application-source-cell";
  return cell;
}

function resetPages() {
  state.pages = {};
  catalogueExpandedFor = "";
  cataloguePageSizes.clear();
  state.expandedWindowGroups.clear();
  state.expandedUniversityGroups.clear();
}

function makeTextStack(primary, secondary, primaryClass = "date-primary") {
  const wrapper = document.createDocumentFragment();
  wrapper.appendChild(
    makeElement("span", { className: primaryClass, text: primary }),
  );
  if (secondary) {
    wrapper.appendChild(
      makeElement("span", { className: "date-secondary", text: secondary }),
    );
  }
  return wrapper;
}

function makeLinkedTextStack(
  primary,
  url,
  secondary,
  primaryClass = "date-primary",
) {
  const wrapper = document.createDocumentFragment();
  wrapper.appendChild(makeLink(primary, url, primaryClass));
  if (secondary) {
    wrapper.appendChild(
      makeElement("span", { className: "date-secondary", text: secondary }),
    );
  }
  return wrapper;
}

function favoriteKey(type, id) {
  return `${type}:${id}`;
}

function toggleFavorite(key) {
  setFavorite(key, !state.favorites.has(key));
  render();
}

function makeFavoriteButton(key) {
  const active = state.favorites.has(key);
  const button = makeElement("button", {
    className: `icon-button favorite-button${active ? " active" : ""}`,
    text: active ? t("favorited") : t("favorite"),
    title: active ? t("removeFavorite") : t("favorite"),
  });
  button.type = "button";
  button.dataset.favoriteKey = key;
  button.setAttribute("aria-pressed", String(active));
  button.addEventListener("click", () => toggleFavorite(key));
  return button;
}

function todayUtc() {
  const now = new Date();
  return new Date(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()));
}

function getStatus(record, today = todayUtc()) {
  return getApplicationStatus(record, today);
}

function isCurrentRecord(record) {
  return (record.trustStatus || "current") === "current";
}

function requiresReview(record) {
  return (
    !isCurrentRecord(record) &&
    !isPredictedRecord(record) &&
    !isRecurringPolicyRecord(record)
  );
}

function daysUntil(dateValue) {
  return Math.ceil((parseDate(dateValue) - todayUtc()) / 86_400_000);
}

function formatDate(value) {
  return boardDateFormatter(state.language).format(parseDate(value));
}

function formatRecordDeadline(record) {
  return formatDeadlineDate(
    record,
    formatDate(record.closesAt),
    state.language,
  );
}

function makeResponsiveDeadline(
  record,
  secondary,
  primaryClass = "date-primary",
) {
  const stack = makeTextStack(
    formatRecordDeadline(record),
    secondary,
    primaryClass,
  );
  // The source column is collapsed on phones. Keep inferred dates labelled
  // even when their section heading has scrolled out of view.
  if (
    secondary &&
    (isPredictedRecord(record) || isRecurringPolicyRecord(record))
  ) {
    stack.lastChild.prepend(
      makeElement("span", {
        className: "mobile-date-kind",
        text: `${t(isPredictedRecord(record) ? "estimate" : "recurringShort")} · `,
      }),
    );
  }
  return stack;
}

function recordIntake(record) {
  // Decoded rows share dictionary entries. The literal label can still
  // distinguish different terms even when their details are identical.
  const details = record.intakeDetails;
  const key = details && typeof details === "object" ? details : record;
  const cached = recordIntakeCache.get(key);
  if (cached && cached.label === record.intake) return cached.value;
  const value = canonicalIntake(record);
  recordIntakeCache.set(key, { label: record.intake, value });
  return value;
}

function deadlineNote(record, status) {
  if (status === "upcoming" || status === "future") {
    const openingDays = daysUntil(record.opensAt);
    if (openingDays === 0) return t("opensToday");
    if (openingDays === 1) return t("opensTomorrow");
    if (openingDays > 1) return `${t("opensIn")} ${openingDays} ${t("days")}`;
  }
  const days = deadlineDaysRemaining(record, daysUntil(record.closesAt));
  if (status === "closed") {
    if (record.cutoffTime && daysUntil(record.closesAt) >= 0)
      return t("statusClosed");
    return `${Math.abs(days)} ${t("daysAgo")}`;
  }
  if (days === 0) return t("dueToday");
  if (days === 1) return t("dueTomorrow");
  if (days > 1) return `${days} ${t("daysLeft")}`;
  return windowIntakeLabel(record, state.language);
}

function sourceMonitorDescription(record) {
  const monitor = record.sourceMonitor || {};
  if (monitor.changed) return [t("sourceChanged"), "candidate"];
  if (monitor.corroborated) return [t("sourceCorroborated"), "verified"];
  if (monitor.status === "ok") return [t("sourceOk"), "verified"];
  if (monitor.status === "blocked") return [t("sourceBlocked"), "candidate"];
  if (monitor.status === "error" || monitor.status === "http-error") {
    return [t("sourceError"), "homepage"];
  }
  return [t("sourceUnchecked"), "homepage"];
}

function sourcePresentation(record) {
  if (isPredictedRecord(record)) {
    return [t("estimateBadge"), "predicted"];
  }
  if (isRecurringPolicyRecord(record)) {
    return [t("recurringPolicyBadge"), "recurring"];
  }
  if (record.trustStatus === "needs-review") {
    return [t("officialNeedsReview"), "candidate"];
  }
  if (record.trustStatus === "stale") {
    return [t("officialStale"), "candidate"];
  }
  if (record.trustStatus === "source-unavailable") {
    return [t("officialSourceUnavailable"), "homepage"];
  }
  return sourceMonitorDescription(record);
}

function sourceEvidenceText(record) {
  if (isPredictedRecord(record)) {
    return `${t("reference")} ${record.sourceCycle} · ${predictionConfidenceText(record)}`;
  }
  if (isRecurringPolicyRecord(record)) {
    return `${t("policyCheckedOn")} ${record.policyCheckedAt} · ${t("recurringYearMapped")}`;
  }
  return `${t("verifiedOn")} ${record.verifiedAt}`;
}

function sourceLinkLabel(record) {
  if (isPredictedRecord(record)) return t("viewReference");
  if (isRecurringPolicyRecord(record)) return t("viewRecurringPolicy");
  return t("viewOfficial");
}

let detailRequest = 0;

function hideWindowDetail() {
  detailRequest++;
  const panel = document.getElementById("window-detail-panel");
  if (panel) panel.hidden = true;
  document.body.classList.remove("window-detail-open");
}

function closeWindowDetail() {
  hideWindowDetail();
  if (location.hash.startsWith("#round-")) {
    history.replaceState(
      history.state,
      "",
      location.pathname + location.search,
    );
  }
}

function detailField(label, value) {
  const row = makeElement("div", { className: "window-detail-field" });
  row.append(
    makeElement("span", { text: label }),
    makeElement("strong", { text: value }),
  );
  return row;
}

async function openWindowDetail(record, status = getStatus(record)) {
  const request = ++detailRequest;
  await hydrateRecordDetails(record);
  if (request !== detailRequest) return;
  const panel = document.getElementById("window-detail-panel");
  const body = document.getElementById("window-detail-body");
  const actions = document.getElementById("window-detail-header-actions");
  if (!panel || !body || !actions) return;

  const schoolText = schoolLabels(record, state.language);
  const intake = windowIntakeLabel(record, state.language);
  const localizedRound = roundLabel(record.round, state.language);
  const programmeName = programmeLabel(
    record.scopeId,
    record.program,
    state.language,
  );
  const [sourceStatus, sourceClass] = sourcePresentation(record);

  const heading = makeElement("section", {
    className: "window-detail-heading",
  });
  const schoolRow = makeElement("div", {
    className: "window-detail-school-row",
  });
  schoolRow.append(
    makeElement("h2", { text: schoolText.primary }),
    makeElement("span", {
      className: "rank-cell",
      text: formatRank(
        selectedRankForUniversity(record.universityId)?.rankDisplay ||
          record.qsRank,
      ),
    }),
  );
  heading.append(
    schoolRow,
    makeElement("p", {
      className: "school-meta",
      text: [schoolText.secondary, countryLabel(record.country, state.language)]
        .filter(Boolean)
        .join(" · "),
    }),
    makeLink(
      programmeName,
      record.applicationUrl,
      "program-link window-detail-programme",
    ),
  );

  const deadline = makeElement("section", {
    className: "window-detail-deadline",
  });
  deadline.append(
    makeElement("span", { text: t("deadline") }),
    makeElement("strong", { text: formatRecordDeadline(record) }),
    makeElement("small", { text: deadlineNote(record, status) }),
  );
  if (record.prerequisite) {
    deadline.append(
      makeElement("p", {
        className: "window-prerequisite",
        text: guidanceText(record.prerequisite),
      }),
      makeLink(
        t("schoolInstructions"),
        record.prerequisite.sourceUrl,
        "source-link",
      ),
    );
  }

  const info = makeElement("section", { className: "window-detail-section" });
  info.append(
    makeElement("h3", { text: t("mobileWindowDetails") }),
    detailField(t("opens"), formatDate(record.opensAt)),
    detailField(
      t("programmeIntake"),
      `${intake}${localizedRound ? ` · ${localizedRound}` : ""}`,
    ),
    detailField(
      t("applicantGroup"),
      applicantCategoryText(record.applicantCategories),
    ),
    detailField(t("statusTabsLabel"), statusLabels()[status]?.title || status),
  );

  const source = makeElement("section", {
    className: "window-detail-section window-detail-source",
  });
  const sourceHeader = makeElement("div", {
    className: "window-detail-source-header",
  });
  sourceHeader.append(
    makeElement("h3", { text: t("dataSource") }),
    makeElement("span", {
      className: `source-badge ${sourceClass}`,
      text: sourceStatus,
    }),
  );
  source.append(
    sourceHeader,
    makeElement("p", {
      text: sourceEvidenceText(record),
    }),
    makeLink(
      sourceLinkLabel(record),
      record.sourceUrl,
      "primary-button window-detail-source-link",
    ),
  );
  const evidenceText = record.evidence || record.confidenceReason;
  if (evidenceText) {
    source.append(
      makeElement("p", {
        className: "window-detail-evidence",
        text: `${t("evidenceNote")}: ${evidenceText}`,
      }),
    );
  }

  body.replaceChildren(heading, deadline, info, source);

  actions.replaceChildren(
    makeCalendarMenu(record, { notes: [roundContext(record)] }),
    makeFavoriteButton(favoriteKey("window", record.id)),
  );
  panel.hidden = false;
  document.body.classList.add("window-detail-open");
  panel.querySelector("[data-window-detail-close]")?.focus();
}

function showLinkedRound() {
  if (!location.hash.startsWith("#round-")) return;
  const id = location.hash.slice("#round-".length);
  // IDs are unique across the tracker. Do not guess by school or programme,
  // or fetch the archive for an expired bookmark.
  const record = state.data.find((item) => item.id === id);
  const notice = document.getElementById("tracker-load-error");
  if (
    record?.dataStatus !== "official" ||
    !isCurrentRecord(record) ||
    !["open", "upcoming", "future"].includes(getStatus(record))
  ) {
    notice.textContent = t("roundUnavailable");
    notice.hidden = false;
    notice.scrollIntoView({ block: "center" });
    return;
  }
  notice.hidden = true;
  return openWindowDetail(record);
}

function setupWindowDetailPanel() {
  document.querySelectorAll("[data-window-detail-close]").forEach((button) => {
    button.addEventListener("click", closeWindowDetail);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeWindowDetail();
  });
  window.addEventListener("hashchange", (event) => {
    if (new URL(event.oldURL).hash.startsWith("#round-")) {
      hideWindowDetail();
    }
    showLinkedRound();
  });
}

async function downloadFavoriteCalendars() {
  if (!(await loadForInteraction(ensureSavedRecords()))) return;
  updateFavoriteControls();
  const records = state.data.filter(
    (record) =>
      isCurrentRecord(record) &&
      state.favorites.has(favoriteKey("window", record.id)),
  );
  if (!records.length) return;
  const events = records.flatMap((record) =>
    icsEventLines(record, undefined, { notes: [roundContext(record)] }),
  );
  const body = [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//GradWindow//Favorite Deadlines//CN",
    ...events,
    "END:VCALENDAR",
  ].join("\r\n");
  const blob = new Blob([body], { type: "text/calendar;charset=utf-8" });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "gradwindow-favorite-deadlines.ics";
  anchor.click();
  URL.revokeObjectURL(url);
}

const filterCollator = new Intl.Collator("zh-CN");

function uniqueSorted(values) {
  return [...new Set(values)].sort(filterCollator.compare);
}

function populateSelect(elementId, values, labeler, requestedValue) {
  const select = document.getElementById(elementId);
  const selected = requestedValue ?? select.value;
  [...select.options].slice(1).forEach((option) => option.remove());
  values.forEach((value) => {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = labeler(value);
    select.appendChild(option);
  });
  select.value = selected;
  if (select.selectedIndex === -1) select.value = "all";
  return select.value;
}

function filterOptionRecords() {
  const options = searchBoard?.options || inputSlice?.options;
  const records = options
    ? options.filter((r) => selectedRankForUniversity(r.universityId))
    : recordsInSelectedRanking();
  return records.concat(
    (deadlineFilters || state.reviewedDeadlines).filter((r) =>
      selectedRankForUniversity(r.universityId),
    ),
  );
}

function populateIntakeSelect(intakes) {
  const select = document.getElementById("intake-filter");
  const selected = state.intake;
  select.replaceChildren();
  const allOption = document.createElement("option");
  allOption.value = "all";
  allOption.textContent = t("allIntakes");
  select.appendChild(allOption);

  [...intakes.values()].sort(compareIntakes).forEach((intake) => {
    const option = document.createElement("option");
    option.value = intake.key;
    option.textContent = intakeLabel(intake, state.language);
    select.appendChild(option);
  });
  select.value = [...select.options].some((option) => option.value === selected)
    ? selected
    : "all";
}

function buildSelectedRankingDefinition() {
  if (state.ranking === "qs") {
    return {
      id: "qs",
      shortLabel: "QS",
      available: true,
      rows: state.universities
        .filter((university) => university.qsPosition != null)
        .map((university) => ({
          id: university.id,
          universityId: university.id,
          school: university.school,
          schoolZh: university.schoolZh,
          schoolAliasesZh: university.schoolAliasesZh || [],
          country: university.country,
          region: university.region,
          rankPosition: university.qsPosition,
          rankDisplay: university.rankDisplay,
          rankingOnly: false,
        })),
    };
  }
  const ranking = state.rankingPayload.rankings?.[state.ranking];
  if (!LIVE_RANKINGS.has(state.ranking) || !ranking) {
    return { id: state.ranking, available: false, rows: [] };
  }
  return { id: state.ranking, available: true, rows: [], ...ranking };
}

function selectedRankingContext() {
  if (
    selectedRankingCache?.ranking === state.ranking &&
    selectedRankingCache.universities === state.universities &&
    selectedRankingCache.rankingPayload === state.rankingPayload
  ) {
    return selectedRankingCache;
  }
  const definition = buildSelectedRankingDefinition();
  const rows = definition.available === false ? [] : definition.rows || [];
  selectedRankingCache = {
    ranking: state.ranking,
    universities: state.universities,
    rankingPayload: state.rankingPayload,
    definition,
    index: createRankingIndex(rows),
  };
  return selectedRankingCache;
}

function selectedRankingDefinition() {
  return selectedRankingContext().definition;
}

function rankingForUniversity(universityId) {
  if (!universityId) return "qs";
  if (state.universityById.get(universityId)?.qsPosition != null) return "qs";
  return (
    Object.entries(state.rankingPayload.rankings || {}).find(
      ([rankingId, ranking]) =>
        LIVE_RANKINGS.has(rankingId) &&
        ranking?.available !== false &&
        ranking?.rows?.some((row) => row.universityId === universityId),
    )?.[0] || "qs"
  );
}

function selectedRankByUniversityId() {
  return selectedRankingContext().index.byUniversityId;
}

function selectedRankForUniversity(universityId) {
  return selectedRankByUniversityId().get(universityId) || null;
}

function activeInputSlice() {
  return (
    inputSlice &&
    !state.closedLoaded &&
    state.search.trim() &&
    window.gradwindowSearchPart(state.search, inputSlice.part) ===
      inputSlice.part
  );
}

function recordsInSelectedRanking() {
  const context = selectedRankingContext();
  const data = activeInputSlice()
    ? inputSlice.rows
    : homeBoard?.rows || state.data;
  if (context.recordsSource !== data) {
    context.recordsSource = data;
    context.records = filterRecordsToRanking(
      data,
      context.index.rows,
      context.index.universityIds,
    );
  }
  return context.records;
}

function selectedDirectoryUniversities() {
  const context = selectedRankingContext();
  if (context.directory && context.directorySource === state.universityById)
    return context.directory;
  context.directorySource = state.universityById;
  context.directory = context.index.rows.map((rankingRow) => {
    const university = rankingRow.universityId
      ? state.universityById.get(rankingRow.universityId)
      : null;
    if (university) {
      return {
        ...university,
        rankPosition: rankingRow.rankPosition,
        rankDisplay: rankingRow.rankDisplay,
        rankingSourceUrl: rankingRow.sourceUrl || "",
        rankingOnly: false,
      };
    }
    return {
      id: `${state.ranking}:${rankingRow.id}`,
      school: rankingRow.school,
      schoolZh: rankingRow.schoolZh || "",
      schoolAliasesZh: rankingRow.schoolAliasesZh || [],
      country: rankingRow.country,
      region: rankingRow.region,
      rankPosition: rankingRow.rankPosition,
      rankDisplay: rankingRow.rankDisplay,
      rankingSourceUrl: rankingRow.sourceUrl || "",
      rankingOnly: true,
      admissionsDiscovery: "ranking-only",
      admissionsUrl: "",
      homepageUrl: "",
      monitor: {},
      windowPolicy: null,
      coverage: null,
    };
  });
  return context.directory;
}

function rankingShortLabel() {
  return selectedRankingDefinition().shortLabel || "QS";
}

function rankColumnLabel() {
  return `${rankingShortLabel()} ${t("rank")}`;
}

function makeRankCell(rankDisplay) {
  return makeCell(
    t("rank"),
    makeElement("span", {
      className: "rank-prefix",
      text: rankingShortLabel(),
    }),
    makeElement("span", {
      className: "rank-cell",
      text: formatRank(rankDisplay),
    }),
  );
}

function rankRangeLabel(limit) {
  return t("rankRangeTop")
    .replace("{ranking}", rankingShortLabel())
    .replace("{limit}", limit);
}

function matchesRegion({ region }) {
  return state.region === "all" || state.region === region;
}

function matchesGeography(school) {
  return (
    matchesRegion(school) &&
    (state.country === "all" || state.country === school.country)
  );
}

function refreshCountryOptions(universities = selectedDirectoryUniversities()) {
  state.country = populateSelect(
    "country-filter",
    uniqueSorted(
      universities
        .filter(matchesRegion)
        .map(({ country }) => country)
        .filter(Boolean),
    ),
    (country) => countryLabel(country, state.language),
    state.country,
  );
}

function refreshFilterOptions() {
  const universities = selectedDirectoryUniversities();
  state.region = populateSelect(
    "region-filter",
    uniqueSorted(universities.map(({ region }) => region).filter(Boolean)),
    (region) => regionLabel(region, state.language),
    state.region,
  );
  refreshCountryOptions(universities);
  // Packed records share category arrays. Expand each set once while
  // collecting both menus from the same ranking and deadline selection.
  const intakes = new Map();
  const categorySets = new Set();
  for (const record of filterOptionRecords()) {
    if (record.applicantCategories)
      categorySets.add(record.applicantCategories);
    const intake = recordIntake(record);
    if (
      Number.isFinite(intake.year) &&
      (intake.term !== "academic" || record.dataStatus === "deadline-only")
    )
      intakes.set(intake.key, intake);
  }
  populateIntakeSelect(intakes);
  populateSelect(
    "applicant-filter",
    uniqueSorted([...categorySets].flat()),
    (category) => applicantCategoryText([category]),
  );
}

function updateRankingAvailability() {
  const select = document.getElementById("ranking-filter");
  [...select.options].forEach((option) => {
    if (option.value === "qs") return;
    const ranking = state.rankingPayload.rankings?.[option.value];
    option.disabled =
      !LIVE_RANKINGS.has(option.value) ||
      !ranking ||
      ranking.available === false ||
      !ranking.rows?.length;
  });
}

function updateRankRangeOptions() {
  const rankRangeSelect = document.getElementById("rank-range-filter");
  if (!rankRangeSelect) return;
  [...rankRangeSelect.options].forEach((option) => {
    option.textContent = rankRangeLabel(option.value);
  });
  rankRangeSelect.value = [...rankRangeSelect.options].some(
    (option) => option.value === state.rankLimit,
  )
    ? state.rankLimit
    : "200";
}

function recordSearchText(record) {
  // Rounds, applicant categories and closed cycles share one search text.
  const key = [record.universityId, record.scopeId, record.program].join("\0");
  if (!recordSearchTextCache.has(key)) {
    recordSearchTextCache.set(key, windowSearchText(record));
  }
  return recordSearchTextCache.get(key);
}

function filteredRecords(matches) {
  const query = programmeSearchText(state.search);
  const ranks = selectedRankByUniversityId();
  const limit = Number(state.rankLimit);
  return recordsInSelectedRanking().filter((record) => {
    return (
      (!state.selectedUniversityId ||
        record.universityId === state.selectedUniversityId) &&
      !pausedProgrammeIds.has(record.scopeId) &&
      (!query ||
        recordSearchText(record).includes(query) ||
        matches.scopes.get(record.universityId)?.has(record.scopeId)) &&
      matchesGeography(record) &&
      (state.intake === "all" || recordIntake(record).key === state.intake) &&
      (state.applicantCategory === "all" ||
        record.applicantCategories?.includes(state.applicantCategory)) &&
      (state.deadlineRange === "all" ||
        (() => {
          const remaining = deadlineDaysRemaining(
            record,
            daysUntil(record.closesAt),
          );
          return remaining >= 0 && remaining <= Number(state.deadlineRange);
        })()) &&
      (state.selectedUniversityId ||
        (ranks.get(record.universityId)?.rankPosition || 999) <= limit) &&
      (!state.favoritesOnly ||
        state.favorites.has(favoriteKey("window", record.id)) ||
        state.favorites.has(favoriteKey("university", record.universityId))) &&
      (state.dateType === "all" ||
        (state.dateType === "official" &&
          !isPredictedRecord(record) &&
          !isRecurringPolicyRecord(record)) ||
        (state.dateType === "recurring" && isRecurringPolicyRecord(record)) ||
        (state.dateType === "estimated" && isPredictedRecord(record)))
    );
  });
}

function directoryUniversities() {
  return selectedDirectoryUniversities().filter((university) => {
    return (
      (!state.selectedUniversityId ||
        university.id === state.selectedUniversityId) &&
      matchesGeography(university) &&
      (state.selectedUniversityId ||
        university.rankPosition <= Number(state.rankLimit)) &&
      (!state.favoritesOnly ||
        state.favorites.has(favoriteKey("university", university.id)))
    );
  });
}

function catalogueMatches() {
  const index =
    state.status === "deadlines" && deadlineIndex.size
      ? deadlineIndex
      : programmeIndex;
  if (
    programmeLookup?.query !== state.search ||
    programmeLookup.index !== index ||
    programmeLookup.ranking !== state.ranking
  ) {
    programmeLookup = {
      query: state.search,
      ranking: state.ranking,
      index,
      ...findProgrammes(
        selectedDirectoryUniversities(),
        index,
        state.search,
        programmeTextCache,
      ),
    };
  }
  return programmeLookup;
}

function matchesReviewedDeadline(record) {
  if (!["all", "official"].includes(state.dateType)) return false;
  if (
    state.applicantCategory !== "all" &&
    !record.applicantCategories.includes(state.applicantCategory)
  )
    return false;
  if (state.intake !== "all" && recordIntake(record).key !== state.intake)
    return false;
  if (state.status !== "deadlines" && state.deadlineRange === "all")
    return true;
  const remaining = deadlineDaysRemaining(record, daysUntil(record.closesAt));
  if (state.status === "deadlines" && remaining < 0) return false;
  if (state.deadlineRange === "all") return true;
  return remaining >= 0 && remaining <= Number(state.deadlineRange);
}

function recordOrder() {
  const ranks = selectedRankByUniversityId();
  const rank = (record) => ranks.get(record.universityId)?.rankPosition || 999;
  if (state.sort === "opens") {
    return (a, b) =>
      a.opensAt.localeCompare(b.opensAt) ||
      a.closesAt.localeCompare(b.closesAt) ||
      rank(a) - rank(b);
  }
  if (state.sort === "deadline") {
    return (a, b) =>
      a.closesAt.localeCompare(b.closesAt) ||
      a.opensAt.localeCompare(b.opensAt) ||
      rank(a) - rank(b);
  }
  return (a, b) => rank(a) - rank(b) || a.closesAt.localeCompare(b.closesAt);
}

function hasActiveSearch() {
  return Boolean(state.selectedUniversityId || state.search.trim());
}

function activeNonStatusFilter() {
  return (
    hasActiveSearch() ||
    state.ranking !== "qs" ||
    state.region !== "all" ||
    state.country !== "all" ||
    state.intake !== "all" ||
    state.applicantCategory !== "all" ||
    state.deadlineRange !== "all" ||
    state.dateType !== "all" ||
    state.rankLimit !== "200" ||
    state.favoritesOnly
  );
}

function syncFilterInputs() {
  document.getElementById("hero-search-input").value = state.search;
  document.getElementById("ranking-filter").value = state.ranking;
  refreshFilterOptions();
  document.getElementById("intake-filter").value = state.intake;
  document.getElementById("applicant-filter").value = state.applicantCategory;
  document.getElementById("deadline-range-filter").value = state.deadlineRange;
  document.getElementById("date-type-filter").value = state.dateType;
  updateRankRangeOptions();
}

async function resetFilter(filter) {
  if (filter === "search" && searchBoard && !(await restoreSearchBoard()))
    return;
  if (
    filter === "search" &&
    state.status === "all" &&
    cataloguePart &&
    !(await expandCatalogue())
  )
    return;
  if (filter === "dateType" && !(await restoreAllDates())) return;
  if (
    filter === "university" &&
    (state.status === "all" ||
      (state.status !== "deadlines" && state.search.trim())) &&
    !(await expandCatalogue())
  )
    return;
  if (filter === "search") state.search = "";
  if (filter === "university") state.selectedUniversityId = "";
  if (filter === "ranking") {
    state.ranking = "qs";
    state.region = "all";
    state.intake = "all";
  }
  if (filter === "region") state.region = "all";
  if (filter === "country") state.country = "all";
  if (filter === "intake") state.intake = "all";
  if (filter === "applicantCategory") state.applicantCategory = "all";
  if (filter === "deadlineRange") state.deadlineRange = "all";
  if (filter === "rankLimit") state.rankLimit = "200";
  if (filter === "favorites") state.favoritesOnly = false;
  syncFilterInputs();
  resetPages();
  syncUrl();
  render();
}

async function expandCatalogue() {
  if (!state.selectedUniversityId && !cataloguePart) return true;
  const request = beginViewRequest();
  const ready = await loadForInteraction(ensureCatalogue("", ""), request);
  if (!ready || request !== viewRequest) return false;
  if (programmeCataloguePromise) return true;
  render();
  return false;
}

async function restoreAllDates() {
  const request = beginViewRequest();
  if (
    !(await loadForInteraction(ensureSupplement(), request)) ||
    request !== viewRequest
  )
    return false;
  state.dateType = "all";
  return true;
}

async function clearFilters() {
  if (state.status === "all" && !(await expandCatalogue())) return;
  if (!(await restoreAllDates())) return;
  state.search = "";
  state.selectedUniversityId = "";
  state.ranking = "qs";
  state.region = "all";
  state.country = "all";
  state.intake = "all";
  state.applicantCategory = "all";
  state.deadlineRange = "all";
  state.rankLimit = "200";
  state.favoritesOnly = false;
  syncFilterInputs();
  resetPages();
  syncUrl();
  render();
}

function activeFilterItems() {
  const items = [];
  if (state.selectedUniversityId) {
    items.push({
      key: "university",
      label:
        state.universityById.get(state.selectedUniversityId)?.school ||
        state.selectedUniversityId,
    });
  }
  if (state.search.trim()) {
    items.push({
      key: "search",
      label: `${t("searchFilterChip")}: ${state.search.trim()}`,
    });
  }
  if (state.ranking !== "qs") {
    items.push({
      key: "ranking",
      label:
        document.getElementById("ranking-filter").selectedOptions[0]
          ?.textContent || rankingShortLabel(),
    });
  }
  if (state.region !== "all") {
    items.push({
      key: "region",
      label: regionLabel(state.region, state.language),
    });
  }
  if (state.country !== "all") {
    items.push({
      key: "country",
      label: countryLabel(state.country, state.language),
    });
  }
  if (state.intake !== "all") {
    items.push({
      key: "intake",
      label:
        document.getElementById("intake-filter").selectedOptions[0]
          ?.textContent || state.intake,
    });
  }
  if (state.applicantCategory !== "all") {
    items.push({
      key: "applicantCategory",
      label: applicantCategoryText([state.applicantCategory]),
    });
  }
  if (state.deadlineRange !== "all") {
    items.push({
      key: "deadlineRange",
      label: t("deadlineWithinDays").replace("{days}", state.deadlineRange),
    });
  }
  if (state.dateType !== "all") {
    items.push({
      key: "dateType",
      label: t(
        state.dateType === "official"
          ? "officialOnly"
          : state.dateType === "recurring"
            ? "recurringOnly"
            : "estimatedOnly",
      ),
    });
  }
  if (state.rankLimit !== "200") {
    items.push({ key: "rankLimit", label: rankRangeLabel(state.rankLimit) });
  }
  if (state.favoritesOnly) {
    items.push({ key: "favorites", label: t("favoritesOnly") });
  }
  return items;
}

function makeFilterChip(item) {
  const button = makeElement("button", {
    className: "active-filter-chip",
    title: `${t("clearFilters")}: ${item.label}`,
  });
  button.type = "button";
  button.append(
    makeElement("span", { text: item.label }),
    makeElement("span", { className: "active-filter-chip-remove", text: "×" }),
  );
  button.addEventListener("click", () => resetFilter(item.key));
  return button;
}

function updateResultsToolbar(
  records,
  universities,
  exceptionUniversities,
  pendingReviewRecords = [],
  catalogueCount = 0,
) {
  const universityIds = new Set(
    [...records, ...pendingReviewRecords]
      .map((record) => record.universityId)
      .filter(Boolean),
  );
  if (state.status === "exception") {
    exceptionUniversities.forEach((university) =>
      universityIds.add(university.id),
    );
  }
  if (
    state.status === "all" ||
    state.status === "deadlines" ||
    state.status === "unknown" ||
    hasActiveSearch()
  ) {
    universities.forEach((university) => universityIds.add(university.id));
  }
  const resultCount = document.getElementById("results-school-count");
  const boardMode = document.querySelector(".board-mode");
  if (boardMode)
    boardMode.hidden =
      !records.length && !(state.status === "deadlines" && catalogueCount);
  const sourceNote = document.getElementById("results-source-note");
  const note = records.some(isPredictedRecord)
    ? "includesEstimates"
    : records.some(isRecurringPolicyRecord)
      ? "includesRecurring"
      : "";
  sourceNote.hidden = state.dateType !== "all" || !note;
  sourceNote.textContent = note ? t(note) : "";
  const dateLabel = document.getElementById("school-date-label");
  dateLabel.textContent = t(
    note && records.some((record) => recordProvenance(record) === "official")
      ? "verifiedDeadlines"
      : "nextDeadlineLabel",
  );
  dateLabel.hidden =
    state.boardMode !== "school" ||
    state.status !== "open" ||
    !records.length ||
    hasActiveSearch() ||
    state.favoritesOnly;
  document.querySelectorAll("[data-board-mode]").forEach((button) => {
    button.setAttribute(
      "aria-pressed",
      String(button.dataset.boardMode === state.boardMode),
    );
  });
  resultCount.textContent = universityCountText(universityIds.size, t);
  resultCount.dataset.count = String(universityIds.size);
  const dates = records.length + pendingReviewRecords.length;
  document.getElementById("results-window-count").textContent =
    !dates && catalogueCount
      ? programmeCountText(catalogueCount)
      : windowCountText(dates, t);

  const chipContainer = document.getElementById("active-filter-chips");
  const filters = activeFilterItems();
  chipContainer.replaceChildren(...filters.map(makeFilterChip));
  if (filters.length) {
    const clearButton = makeElement("button", {
      className: "clear-filter-button",
      text: t("clearFilters"),
    });
    clearButton.type = "button";
    clearButton.addEventListener("click", clearFilters);
    chipContainer.appendChild(clearButton);
    chipContainer.setAttribute("aria-label", t("activeFilters"));
  } else {
    chipContainer.removeAttribute("aria-label");
  }

  updateGroupActions();
}

function updateGroupActions() {
  const groupRows = [
    ...document.querySelectorAll(
      ".university-group-parent[data-group-key], .review-window-heading[data-group-key], .school-history-entry[data-group-key], .history-results[data-group-key]",
    ),
  ];
  const groupActions = document.getElementById("group-view-actions");
  groupActions.hidden = groupRows.length === 0;
  if (groupRows.length) {
    const expandedCount = groupRows.filter(
      (row) => row.dataset.groupState === "expanded",
    ).length;
    document.getElementById("expand-visible-groups").disabled = !groupRows.some(
      (row) =>
        row.classList.contains("university-group-parent") &&
        row.dataset.groupState !== "expanded",
    );
    document.getElementById("collapse-visible-groups").disabled =
      expandedCount === 0;
  }
}

function setVisibleUniversityGroups(expanded) {
  document
    .querySelectorAll(
      ".university-group-parent[data-group-key], .review-window-heading[data-group-key], .school-history-entry[data-group-key], .history-results[data-group-key]",
    )
    .forEach((row) => {
      if (expanded && !row.classList.contains("university-group-parent"))
        return;
      if (expanded) state.expandedUniversityGroups.add(row.dataset.groupKey);
      else state.expandedUniversityGroups.delete(row.dataset.groupKey);
    });
  render();
}

function updateStatusTabs(focusStatus = "") {
  document.getElementById("mobile-status").value = state.favoritesOnly
    ? "saved"
    : state.status;
  document.querySelectorAll('[role="tab"]').forEach((tab) => {
    const active = tab.hasAttribute("data-saved-tab")
      ? state.favoritesOnly
      : !state.favoritesOnly && tab.dataset.status === state.status;
    tab.classList.toggle("active", active);
    if (tab.matches('[role="tab"]')) {
      tab.setAttribute("aria-selected", String(active));
      tab.tabIndex = active ? 0 : -1;
    }
    if (focusStatus && tab.dataset.status === focusStatus) {
      tab.focus();
      tab.scrollIntoView({ block: "nearest", inline: "center" });
    }
  });
}

function intakeAndRound(record) {
  return [
    windowIntakeLabel(record, state.language),
    roundLabel(applicationRound(record), state.language),
  ]
    .filter(Boolean)
    .join(" · ");
}

function createRow(record, status, windowGroup = null) {
  const row = document.createElement("tr");
  row.className = "window-card-row";
  row.tabIndex = 0;
  row.dataset.detailHint = t("mobileCardHint");
  const days = deadlineDaysRemaining(record, daysUntil(record.closesAt));
  const deadlineClass =
    isCurrentRecord(record) && status === "open" && days >= 0 && days <= 14
      ? "deadline-soon"
      : "";

  const rank =
    selectedRankForUniversity(record.universityId)?.rankDisplay ||
    record.qsRank;
  const school = makeSchoolDisplay(record, state.language);
  const programme = makeLinkedTextStack(
    programmeLabel(record.scopeId, record.program, state.language),
    record.applicationUrl,
    intakeAndRound(record),
    "program-link date-primary",
  );
  programme.prepend(
    makeElement("span", {
      className: "application-action-summary",
      text: provenanceLabel(recordProvenance(record)),
    }),
  );
  if (record.prerequisite) {
    const { shortText, shortTextZh } = record.prerequisite;
    programme.append(
      makeElement("span", {
        className: "date-secondary window-prerequisite",
        text: state.language === "zh" ? shortTextZh || shortText : shortText,
      }),
    );
  }
  if (windowGroup?.collapsible) {
    row.classList.add("window-group-parent");
    const expanded = state.expandedWindowGroups.has(windowGroup.key);
    const hiddenCount = windowGroup.records.length - 1;
    const toggle = makeElement("button", {
      className: "window-group-toggle",
      text: expanded
        ? t("collapseSameDatePrograms")
        : `${t("expandSameDatePrograms")} ${hiddenCount} ${t("moreProgrammes")}`,
      title: expanded
        ? t("collapseSameDatePrograms")
        : `${t("expandSameDatePrograms")} ${hiddenCount} ${t("moreProgrammes")}`,
    });
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.addEventListener("click", (event) => {
      event.stopPropagation();
      if (expanded) state.expandedWindowGroups.delete(windowGroup.key);
      else state.expandedWindowGroups.add(windowGroup.key);
      render();
    });
    programme.appendChild(toggle);
  }
  const source = document.createDocumentFragment();
  const predicted = isPredictedRecord(record);
  const recurring = isRecurringPolicyRecord(record);
  const [sourceStatus, sourceClass] = sourcePresentation(record);
  source.append(
    makeLink(sourceLinkLabel(record), record.sourceUrl, "source-link"),
    makeElement("span", {
      className: `source-badge ${sourceClass}`,
      text: sourceStatus,
    }),
    makeElement("span", {
      className: "date-secondary",
      text: sourceEvidenceText(record),
    }),
  );
  const deadline = makeResponsiveDeadline(
    record,
    deadlineNote(record, status),
    `date-primary ${deadlineClass}`.trim(),
  );
  const calendar = makeCalendarMenu(record, {
    deferOptions: true,
    notes: [roundContext(record)],
  });
  const favorite = makeFavoriteButton(favoriteKey("window", record.id));

  const openDetails = (event) => {
    if (event.target.closest("a, button, details, input, select")) return;
    openWindowDetail(record, status);
  };
  row.addEventListener("click", openDetails);
  row.addEventListener("keydown", (event) => {
    if (event.target === row && (event.key === "Enter" || event.key === " ")) {
      event.preventDefault();
      openDetails(event);
    }
  });

  row.append(
    makeRankCell(rank),
    makeCell(t("university"), school),
    makeCell(t("programme"), programme),
    makeCell(
      t("applicantGroup"),
      makeElement("span", {
        className: "applicant-category",
        text: applicantCategoryText(record.applicantCategories),
      }),
    ),
    makeCell(
      t("opens"),
      makeTextStack(
        formatDate(record.opensAt),
        predicted
          ? t("estimatedOpen")
          : recurring
            ? t("mappedRecurringOpen")
            : t("applicationsOpen"),
      ),
    ),
    makeCell(t("deadline"), deadline),
    makeActionsCell(favorite, calendar),
    makeSourceCell(source),
  );
  return row;
}

function programmeCountText(count) {
  return `${count} ${t(count === 1 ? "oneProgramme" : "programmes")}`;
}

function createUniversityGroupRow(universityGroup, status) {
  const representative = universityGroup.records[0];
  const row = document.createElement("tr");
  const expanded = state.expandedUniversityGroups.has(universityGroup.key);
  row.className = `window-card-row university-group-parent university-group-parent--${
    expanded ? "expanded" : "collapsed"
  }`;
  row.dataset.groupKey = universityGroup.key;
  row.dataset.groupState = expanded ? "expanded" : "collapsed";
  const records = universityGroup.records;
  const rank =
    selectedRankForUniversity(representative.universityId)?.rankDisplay ||
    representative.qsRank;
  const school = makeSchoolDisplay(representative, state.language);

  const programmes = new Set(
    records.map((record) => record.homeScope ?? record.scopeId),
  );
  const { summary: programmeSummary, toggle } = makeSchoolGroupSummary(
    programmes.size,
    records.length,
    expanded,
    t,
  );
  const toggleGroup = async () => {
    if (!row.isConnected) return;
    const { key } = universityGroup;
    const wasExpanded = state.expandedUniversityGroups.has(key);
    if (wasExpanded) state.expandedUniversityGroups.delete(key);
    else state.expandedUniversityGroups.add(key);
    const focused = document.activeElement === toggle;
    const view = viewRequest;
    // An expansion does not change the order, counts or other schools. Only
    // patch a current, complete group. Let the full renderer handle loading,
    // including a second click while the same school's request is pending.
    if (
      status === "open" &&
      state.status === "open" &&
      state.boardMode === "school" &&
      !activeNonStatusFilter() &&
      !state.user &&
      !state.favorites.size &&
      !pendingHomeRender &&
      !homeRequest &&
      expanded === wasExpanded &&
      Date.now() < nextStatusChange &&
      records.every((record) => record.id)
    ) {
      replaceUniversityRows(row, universityGroup, status);
    } else {
      await render();
    }
    if (
      focused &&
      view === viewRequest &&
      document.activeElement === document.body &&
      state.expandedUniversityGroups.has(key) !== wasExpanded
    ) {
      document
        .querySelector(
          `[data-group-key="${CSS.escape(key)}"] .university-group-toggle`,
        )
        ?.focus({ preventScroll: true });
    }
  };
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleGroup();
  });
  const provenance = groupRecordsByProvenance(records);
  programmeSummary.appendChild(
    makeElement("span", {
      className: "application-trust-summary school-group-trust",
      text: provenance
        .map(
          ({ kind, records }) => `${records.length} ${provenanceLabel(kind)}`,
        )
        .join(" · "),
    }),
  );
  if (status === "all") {
    programmeSummary.appendChild(
      makeElement("span", {
        className: "application-trust-summary",
        text: ["open", "upcoming", "future", "closed"]
          .map((windowStatus) => {
            const count = records.filter(
              (record) => getStatus(record) === windowStatus,
            ).length;
            return count
              ? `${statusLabels()[windowStatus].title} · ${count}`
              : "";
          })
          .filter(Boolean)
          .join(" / "),
      }),
    );
  }
  row.addEventListener("click", (event) => {
    if (event.target.closest("a, button")) return;
    toggleGroup();
  });

  const activeRecords =
    status === "all"
      ? records.filter((record) => getStatus(record) !== "closed")
      : records;
  const dateRecords = activeRecords.length ? activeRecords : records;
  const { earliestOpen, nearestDeadline } = schoolDateRange(
    dateRecords,
    status === "all" && !activeRecords.length,
  );
  const deadlineStatus = status === "all" ? getStatus(nearestDeadline) : status;
  const daysLeft = deadlineDaysRemaining(
    nearestDeadline,
    daysUntil(nearestDeadline.closesAt),
  );
  if (deadlineStatus === "open" && daysLeft >= 0 && daysLeft <= 7) {
    row.classList.add("closing-week");
  }
  const source = makeElement("span", {
    className: `source-badge ${isPredictedRecord(records[0]) ? "predicted" : isRecurringPolicyRecord(records[0]) ? "recurring" : "discovered"} school-group-source`,
    text: provenance.map(({ kind }) => provenanceLabel(kind)).join(" · "),
  });

  row.append(
    makeRankCell(rank),
    makeCell(t("university"), school),
    makeCell(t("programme"), programmeSummary),
    makeCell(
      t("applicantGroup"),
      makeElement("span", {
        className: "applicant-category",
        text: t("multipleApplicantGroups"),
      }),
    ),
    makeCell(
      t("opens"),
      earliestOpen
        ? makeTextStack(formatDate(earliestOpen), t("earliestOpening"))
        : makeElement("span", { text: "—" }),
    ),
    makeCell(
      t("deadline"),
      nearestDeadline.cutoffTime
        ? makeTextStack(
            formatDate(nearestDeadline.closesAt),
            formatCutoffTime(nearestDeadline.cutoffTime),
          )
        : makeResponsiveDeadline(
            nearestDeadline,
            deadlineNote(nearestDeadline, deadlineStatus),
          ),
    ),
    makeActionsCell(makeElement("span", { text: "—" })),
    makeSourceCell(source),
  );
  return row;
}

function markUniversityGroupChild(row, universityGroup) {
  if (!universityGroup) return;
  row.classList.add("university-group-child");
  row.dataset.universityGroup = universityGroup.universityId;
}

function appendWindowGroupRows(
  tbody,
  windowGroup,
  status,
  universityGroup = null,
) {
  const [representative, ...additionalRecords] = windowGroup.records;
  const representativeRow = createRow(
    representative,
    status === "all" ? getStatus(representative) : status,
    windowGroup,
  );
  markUniversityGroupChild(representativeRow, universityGroup);
  tbody.appendChild(representativeRow);
  if (!state.expandedWindowGroups.has(windowGroup.key)) return;
  additionalRecords.forEach((record) => {
    const row = createRow(
      record,
      status === "all" ? getStatus(record) : status,
    );
    row.classList.add("window-group-child");
    markUniversityGroupChild(row, universityGroup);
    tbody.appendChild(row);
  });
}

function predictionConfidenceText(record) {
  const labels = {
    low: t("lowConfidence"),
    medium: t("mediumConfidence"),
    high: t("highConfidence"),
  };
  return `${labels[record.confidence] || t("estimate")} · ${record.evidenceCycleCount} ${t("historicalCycles")}`;
}

function provenanceLabel(kind) {
  return t(
    {
      official: "verifiedDates",
      recurring: "recurringDates",
      predicted: "estimatedDates",
      review: "reviewDates",
    }[kind],
  );
}

function provenanceHeading(kind, status) {
  const heading = statusLabels()[status];
  if (kind === "official") {
    return { ...heading, title: `${t("verifiedDates")} · ${heading.title}` };
  }
  if (kind === "predicted") {
    return {
      title: t(
        {
          open: "estimatedOpenTitle",
          upcoming: "estimatedUpcomingTitle",
          future: "estimatedFutureTitle",
          closed: "estimatedClosedTitle",
        }[status],
      ),
      description: t("estimatedGroupDescription"),
    };
  }
  return {
    title: provenanceLabel(kind),
    description: t(
      kind === "review" ? "reviewGroupDescription" : "recurringYearMapped",
    ),
  };
}

function applicationColumns() {
  return [
    { label: rankColumnLabel(), sort: "rank" },
    t("universityEntry"),
    t("programmeIntake"),
    t("applicantGroup"),
    { label: t("opens"), sort: "opens" },
    { label: t("deadline"), sort: "deadline" },
    `${t("favorite")} / ${t("addCalendar")}`,
    t("dataSource"),
  ];
}

function displayGroups(status, rows) {
  const groups = groupRecordsByProvenance(rows.sort(recordOrder()));
  if (state.boardMode === "school") {
    for (const group of groups)
      group.schools = groupSchoolSummaries(group.records, {
        keyPrefix: `${status}:${group.kind}`,
      });
  }
  return groups;
}

function createGroup(status, { records, kind, schools }) {
  const heading = provenanceHeading(kind, status);
  const groupKey = `${status}:${kind}`;
  const byDeadline = state.boardMode === "deadline";
  const { section, tbody } = createTableSection(
    status,
    heading,
    `${records.length} ${t("windows")}`,
    applicationColumns(),
    byDeadline ? "deadline-table" : "",
  );
  section.dataset.provenance = kind;
  // Paginate equivalent windows, not whole dates. A popular deadline may
  // include hundreds of courses. Existing sorting breaks ties within a date.
  const groups = byDeadline
    ? groupEquivalentWindows(records).sort((a, b) =>
        a.records[0].closesAt.localeCompare(b.records[0].closesAt),
      )
    : schools;
  const { items, start, end, total, page, totalPages } = paginate(
    groupKey,
    groups,
  );
  let lastDeadline;
  items.forEach((group) => {
    const { closesAt, universityId } = group.records[0];
    if (byDeadline && lastDeadline !== closesAt) {
      appendDeadlineDivider(tbody, closesAt, formatDate(closesAt));
      lastDeadline = closesAt;
    }
    const rowStart = tbody.children.length;
    if (byDeadline) appendWindowGroupRows(tbody, group, status);
    else appendUniversityRows(tbody, group, status);
    tbody.children[rowStart].dataset.universityId = universityId;
  });
  if (hasActiveSearch()) section.classList.add("search-window-group");
  section.style.setProperty("--window-rows", tbody.rows.length);
  section.appendChild(
    createPagination(groupKey, { start, end, total, page, totalPages }),
  );
  return section;
}

function paginate(key, items) {
  const pagination = paginateSchools(items, state.pages[key]);
  state.pages[key] = pagination.page;
  return pagination;
}

function createPagination(key, pagination) {
  return createSchoolPagination(pagination, t, (page) => {
    state.pages[key] = page;
    render();
  });
}

function createTableSection(
  status,
  heading,
  countLabel,
  columns,
  tableClass = "",
) {
  return createTrackerTable({
    status,
    heading,
    countLabel,
    columns,
    tableClass,
    sort: state.sort,
    onSort: (sort) => {
      state.sort = sort;
      resetPages();
      syncUrl();
      render();
    },
  });
}

function directoryStatus(university) {
  if (university.rankingOnly) return [t("rankingOnly"), "homepage"];
  const status = university.admissionsDiscovery;
  if (status === "curated") return [t("curatedEntry"), "verified"];
  if (status === "discovered") return [t("discoveredEntry"), "discovered"];
  if (status === "low-confidence") return [t("candidateEntry"), "candidate"];
  return [t("homepageEntry"), "homepage"];
}

function monitorStatus(university) {
  if (university.rankingOnly) return [t("notMonitored"), "homepage"];
  const monitor = university.monitor || {};
  if (monitor.changed) return [t("pageChanged"), "candidate"];
  if (monitor.status === "ok") return [t("checkOk"), "verified"];
  if (monitor.status === "blocked") return [t("accessLimited"), "candidate"];
  if (monitor.status === "error" || monitor.status === "http-error") {
    return [t("checkError"), "homepage"];
  }
  return [t("notChecked"), "homepage"];
}

function policyDescription(university) {
  if (university.rankingOnly) {
    return [t("rankingDataOnly"), t("notInQsMonitor")];
  }
  const policy = university.windowPolicy;
  if (!policy) return [t("policyPending"), t("checkProgramme")];
  const guidance = policy.cycleGuidance?.opensText;
  const windowCount = university.coverage?.windowCount || 0;
  const prefix = windowCount ? `${t("published")} ${windowCount} · ` : "";
  if (policy.model === "programme-specific") {
    return [
      t("programmeDeadline"),
      `${prefix}${guidance ? `${t("nextCycle")}: ${guidance}` : t("programmeVaries")}`,
    ];
  }
  if (policy.model === "mixed") {
    return [
      t("mixedPolicy"),
      `${prefix}${guidance ? `${t("nextCycle")}: ${guidance}` : t("fillsEarly")}`,
    ];
  }
  if (policy.model === "applicant-category") {
    return [
      t("sharedWindow"),
      `${prefix}${guidance ? `${t("nextCycle")}: ${guidance}` : t("categorySpecific")}`,
    ];
  }
  return [t("inheritedPolicy"), t("programmeOverrides")];
}

function mastersAvailabilityDescription(university) {
  if (university.rankingOnly) {
    return [t("unverified"), t("rankingOnlyMasters")];
  }
  const availability = university.windowPolicy?.mastersAvailability;
  if (availability === "broad")
    return [t("broadMasters"), t("representativeAvailable")];
  if (availability === "limited") {
    return [t("limitedMasters"), t("someNotDirect")];
  }
  return [t("unverified"), t("inspectProgramme")];
}

function isExceptionUniversity(university) {
  // A blocked monitor request means the crawler was rejected, not that users
  // lack a usable official route. Keep those universities in the directory.
  return needsManualCheck(university);
}

function renderCoverage() {
  // Coverage remains available in data/coverage.json for development, but the
  // public page no longer exposes the internal build-progress panel.
}

function appendUniversityRows(tbody, universityGroup, status) {
  if (!universityGroup.collapsible) {
    appendWindowGroupRows(tbody, universityGroup.windowGroups[0], status);
    return;
  }
  tbody.appendChild(createUniversityGroupRow(universityGroup, status));
  if (!state.expandedUniversityGroups.has(universityGroup.key)) return;
  const childStart = tbody.children.length;
  universityGroup.windowGroups.forEach((windowGroup) => {
    appendWindowGroupRows(tbody, windowGroup, status, universityGroup);
  });
  const childRows = [...tbody.children].slice(childStart);
  childRows.at(0)?.classList.add("university-group-child--first");
  childRows.at(-1)?.classList.add("university-group-child--last");
}

function replaceUniversityRows(row, universityGroup, status) {
  const fragment = document.createDocumentFragment();
  appendUniversityRows(fragment, universityGroup, status);
  fragment.firstElementChild.dataset.universityId =
    universityGroup.universityId;
  // Equivalent windows and their expanded children belong to the same school.
  while (
    row.nextElementSibling?.classList.contains("university-group-child") &&
    row.nextElementSibling.dataset.universityGroup ===
      universityGroup.universityId
  ) {
    row.nextElementSibling.remove();
  }
  const tbody = row.parentElement;
  row.replaceWith(fragment);
  tbody
    .closest(".application-group")
    .style.setProperty("--window-rows", tbody.rows.length);
  updateGroupActions();
}

function createSchoolWithoutWindowsRow(university) {
  const row = document.createElement("tr");
  row.className = "window-card-row school-without-windows";
  const school = document.createDocumentFragment();
  const labels = schoolLabels(university, state.language);
  const url =
    university.admissionsUrl ||
    university.homepageUrl ||
    university.rankingSourceUrl;
  school.appendChild(
    url
      ? makeLink(labels.primary, url, "school-link")
      : makeElement("span", { className: "school-link", text: labels.primary }),
  );
  school.appendChild(
    makeElement("span", {
      className: "school-meta",
      text: [labels.secondary, countryLabel(university.country, state.language)]
        .filter(Boolean)
        .join(" · "),
    }),
  );
  const source = document.createDocumentFragment();
  if (url)
    source.appendChild(
      makeLink(
        university.rankingOnly ? t("rankingSource") : t("officialWebsite"),
        url,
        "source-link",
      ),
    );
  const reviewActions = makeElement("div", {
    className: "mobile-card-actions",
  });
  reviewActions.appendChild(makeReviewButton(university));
  source.appendChild(reviewActions);
  const programmeInfo = makeElement("div");
  programmeInfo.appendChild(
    makeTextStack(
      t("noVerifiedWindows"),
      t("catalogueDatesUnverified"),
      "date-primary",
    ),
  );
  row.append(
    makeRankCell(university.rankDisplay),
    makeCell(t("university"), school),
    makeCell(t("programme"), programmeInfo),
    makeCell(t("applicantGroup"), makeElement("span", { text: "—" })),
    makeCell(
      t("opens"),
      makeElement("span", { className: "date-primary", text: "—" }),
    ),
    makeCell(
      t("deadline"),
      makeElement("span", { className: "date-primary", text: "—" }),
    ),
    makeActionsCell(
      makeFavoriteButton(favoriteKey("university", university.id)),
    ),
    makeSourceCell(source),
  );
  return row;
}

function appendDeadlineOnlyRows(tbody, university, programme, deadlines) {
  deadlines.forEach((deadline) => {
    const guidance =
      programme.guidance?.intake === deadline.intake &&
      (!programme.guidance.deadlineId ||
        programme.guidance.deadlineId === deadline.id)
        ? programme.guidance
        : null;
    const row = createSchoolWithoutWindowsRow(university);
    row.className =
      "window-card-row university-group-child review-window-row catalogue-programme-row deadline-only-row";
    row.dataset.catalogueSchool = university.id;
    row.dataset.programmeId = programme.id;
    row.dataset.deadlineOnly = deadline.id;
    row.dataset.closesAt = deadline.closesAt;
    const category = applicantCategoryText(deadline.applicantCategories);
    const round = roundLabel(deadline.round, state.language);
    row.children[2].replaceChildren(
      makeLinkedTextStack(
        programmeLabel(programme.id, programme.name, state.language),
        deadline.applicationUrl ||
          programme.applicationUrl ||
          deadline.sourceUrl,
        [
          deadlineIntakeLabel(deadline, state.language),
          round !== category && round,
        ]
          .filter(Boolean)
          .join(" · "),
        "program-link date-primary",
      ),
    );
    const restriction = deadline.restriction;
    const audiences = [];
    if (!restriction || !deadline.applicantCategories.includes("all")) {
      audiences.push(
        makeElement("span", {
          className: "applicant-category",
          text: category,
        }),
      );
    }
    if (restriction) {
      audiences.push(
        makeLink(
          state.language === "zh" ? restriction.zh : restriction.en,
          restriction.sourceUrl,
          "applicant-category",
        ),
      );
    }
    row.children[3].replaceChildren(...audiences);
    if (guidance) {
      row.dataset.guidance = guidance.kind;
      row.children[4].replaceChildren(
        makeLinkedTextStack(
          guidanceText(guidance),
          guidance.sourceUrl,
          `${t("verifiedOn")} ${guidance.verifiedAt}`,
          "source-link",
        ),
      );
    } else {
      row.children[4].replaceChildren(
        makeTextStack("—", t("openingNotVerified")),
      );
    }
    row.children[5].replaceChildren(
      makeTextStack(
        formatDeadlineDate(
          deadline,
          formatDate(deadline.closesAt),
          state.language,
        ),
        deadlineDaysRemaining(deadline, daysUntil(deadline.closesAt)) < 0
          ? `${t("statusClosed")} · ${t("reviewedDeadlineOnly")}`
          : t("reviewedDeadlineOnly"),
      ),
    );
    row.children[6].replaceChildren(makeElement("span", { text: "—" }));
    row.children[7].replaceChildren(
      makeLink(t("officialWebsite"), deadline.sourceUrl, "source-link"),
      makeElement("span", {
        className: "date-secondary",
        text: `${t("verifiedOn")} ${deadline.verifiedAt}`,
      }),
    );
    if (!guidance)
      row.children[7].append(
        makeElement("span", {
          className: "date-secondary",
          text: t("deadlineOnlyNotice"),
        }),
      );
    tbody.appendChild(row);
  });
}

function guidanceText(guidance) {
  return state.language === "zh"
    ? guidance.textZh || guidance.text
    : guidance.text;
}

function catalogueNote(programme, shared) {
  if (programme.admissionStatus === "paused") return t("cataloguePaused");
  if (
    ["conflicting-sources", "intake-unavailable"].includes(
      programme.guidance?.kind,
    )
  )
    return guidanceText(programme.guidance);
  if (shared)
    return t("catalogueShared").replace(
      "{scope}",
      programmeLabel(shared.scopeId, shared.program, state.language),
    );
  const guidance = programme.guidance;
  if (guidance) return guidanceText(guidance);
  return t("catalogueDatesUnverified");
}

function appendCatalogueRows(tbody, university, programmes = []) {
  const parent = createSchoolWithoutWindowsRow(university);
  tbody.appendChild(parent);
  if (!programmes.length) return;
  const key = `catalogue:${university.id}`;
  const expanded = state.expandedUniversityGroups.has(key);
  parent.classList.add(
    "university-group-parent",
    "catalogue-group-parent",
    `university-group-parent--${expanded ? "expanded" : "collapsed"}`,
  );
  parent.dataset.groupKey = key;
  parent.dataset.groupState = expanded ? "expanded" : "collapsed";
  const summary = makeElement("div", { className: "school-group-summary" });
  const heading = makeElement("div", {
    className: "school-group-summary-heading",
  });
  heading.append(
    makeElement("span", {
      className: "school-group-kicker",
      text: t("programmeCatalogue"),
    }),
    makeElement("span", {
      className: "school-group-state",
      text: expanded ? t("schoolGroupExpanded") : t("schoolGroupCollapsed"),
    }),
  );
  const counts = makeElement("div", { className: "school-group-counts" });
  counts.appendChild(
    makeElement("strong", {
      className: "school-group-programme-count",
      text: programmeCountText(programmes.length),
    }),
  );
  const toggle = makeElement("button", {
    className: "window-group-toggle university-group-toggle",
  });
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", String(expanded));
  toggle.append(
    makeElement("span", {
      text: expanded
        ? t("collapseSchoolWindows")
        : `${t("expandSchoolWindows")} ${programmeCountText(programmes.length)}`,
    }),
    makeElement("span", { className: "school-group-chevron", text: "›" }),
  );
  const toggleGroup = () => {
    if (expanded) state.expandedUniversityGroups.delete(key);
    else state.expandedUniversityGroups.add(key);
    render();
  };
  toggle.addEventListener("click", (event) => {
    event.stopPropagation();
    toggleGroup();
  });
  parent.addEventListener("click", (event) => {
    if (!event.target.closest("a, button")) toggleGroup();
  });
  const reviewedCount = programmes.filter((p) => p.deadlines.length).length;
  if (state.status === "deadlines") {
    const nearest = programmes[0].deadlines[0];
    parent.children[4].replaceChildren(
      makeTextStack("—", t("openingNotVerified")),
    );
    parent.children[5].replaceChildren(
      makeTextStack(
        formatDeadlineDate(
          nearest,
          formatDate(nearest.closesAt),
          state.language,
        ),
        t("nextDeadlineLabel"),
      ),
    );
  }
  summary.append(
    heading,
    counts,
    toggle,
    makeElement("span", {
      className: "application-trust-summary school-group-trust",
      text: reviewedCount
        ? `${reviewedCount} · ${t("reviewedDeadlineOnly")} · ${t("openingNotVerified")}`
        : t("catalogueDatesUnverified"),
    }),
  );
  parent.children[2].replaceChildren(summary);
  if (!expanded) return;
  if (programmes.some(({ programme }) => !programme.sourceUrl)) {
    const placeholder = makeElement("tr", {
      className: "catalogue-pagination-row",
    });
    const cell = makeElement("td", { text: t("catalogueLoading") });
    cell.colSpan = 8;
    cell.setAttribute("role", "status");
    placeholder.appendChild(cell);
    tbody.appendChild(placeholder);
    loadCatalogueRows(placeholder, university, programmes);
    return;
  }
  appendCatalogueEntries(tbody, university, programmes);
}

async function loadCatalogueRows(placeholder, university, programmes) {
  const resolveLinks = ({ byId }) =>
    programmes.map((entry) => {
      const p = entry.programme;
      const details = byId.get(p.id);
      if (
        !details?.sourceUrl ||
        details.universityId !== university.id ||
        details.name !== p.name ||
        details.admissionStatus !== p.admissionStatus ||
        details.programmeGroupId !== p.programmeGroupId ||
        details.inheritsWindowFrom !== p.inheritsWindowFrom
      )
        throw new Error("Programme details do not match search results");
      // Preserve the guidance already filtered for the current date and intake.
      return { ...entry, programme: { ...details, guidance: p.guidance } };
    });
  let rows;
  try {
    rows = resolveLinks(await catalogueFile(university.id));
  } catch {
    if (!placeholder.isConnected) return;
    try {
      rows = resolveLinks(await catalogueFile(""));
    } catch (error) {
      console.warn("Programme links unavailable", error);
      placeholder.firstChild.textContent = t("catalogueLoadError");
      return;
    }
  }
  // A newer query, collapse or language switch replaces this placeholder.
  if (!placeholder.isConnected) return;
  const fragment = document.createDocumentFragment();
  appendCatalogueEntries(fragment, university, rows);
  placeholder.replaceWith(fragment);
}

function appendCatalogueEntries(tbody, university, programmes) {
  const limit = cataloguePageSizes.get(university.id) || 20;
  const priority = (entry) =>
    entry.deadlines.length ? 0 : entry.programme.guidance ? 1 : 2;
  const sorted = [...programmes].sort(
    (a, b) =>
      priority(a) - priority(b) ||
      (a.deadlines.length &&
        b.deadlines.length &&
        a.deadlines[0].closesAt.localeCompare(b.deadlines[0].closesAt)) ||
      a.programme.name.localeCompare(b.programme.name),
  );
  sorted
    .slice(0, limit)
    .forEach(({ programme: p, deadlines, shared }, index) => {
      if (deadlines.length) {
        appendDeadlineOnlyRows(tbody, university, p, deadlines);
        return;
      }
      const row = createSchoolWithoutWindowsRow(university);
      row.className =
        "window-card-row university-group-child catalogue-programme-row";
      if (index === 0) row.classList.add("university-group-child--first");
      if (index === Math.min(limit, programmes.length) - 1)
        row.classList.add("university-group-child--last");
      row.dataset.catalogueSchool = university.id;
      row.dataset.programmeId = p.id;
      const paused = p.admissionStatus === "paused";
      const guidance = paused ? null : p.guidance;
      if (guidance) row.dataset.guidance = guidance.kind;
      if (shared) row.dataset.sharedScope = shared.scopeId;
      row.children[2].replaceChildren(
        makeLinkedTextStack(
          programmeLabel(p.id, p.name, state.language),
          p.sourceUrl || p.applicationUrl,
          catalogueNote(p, shared),
          "program-link date-primary",
        ),
      );
      row.children[6].replaceChildren(makeElement("span", { text: "—" }));
      row.children[7].replaceChildren(
        makeLink(
          guidance?.portalUrl ? t("schoolInstructions") : t("officialWebsite"),
          guidance?.sourceUrl || p.sourceUrl || p.applicationUrl,
          "source-link",
        ),
      );
      if (guidance?.portalUrl)
        row.children[7].append(
          makeLink(t("applicationEntry"), guidance.portalUrl, "source-link"),
        );
      if (guidance)
        row.children[7].append(
          makeElement("span", {
            className: "date-secondary",
            text: `${t("verifiedOn")} ${guidance.verifiedAt}`,
          }),
        );
      if (
        !paused &&
        guidance?.kind !== "intake-unavailable" &&
        p.applicationUrl &&
        p.applicationUrl !== p.sourceUrl
      ) {
        row.children[7].append(
          makeLink(t("applicationEntry"), p.applicationUrl, "source-link"),
        );
      }
      tbody.appendChild(row);
    });
  if (limit < programmes.length) {
    const row = document.createElement("tr");
    row.className = "catalogue-pagination-row";
    const cell = document.createElement("td");
    cell.colSpan = 8;
    const more = makeElement("button", {
      className: "window-group-toggle programme-catalogue-more",
      text: t("catalogueMore"),
    });
    more.type = "button";
    more.addEventListener("click", () => {
      cataloguePageSizes.set(university.id, limit + 20);
      render();
    });
    cell.appendChild(more);
    row.appendChild(cell);
    tbody.appendChild(row);
  }
}

// Availability and trust are independent: an inaccessible source does not make
// an unexpired date historical. Review rows remain non-actionable in both cases.
function appendReviewRows(
  tbody,
  university,
  records,
  schoolCell = null,
  kind = "history",
) {
  if (!records.length) return;
  const historical = kind === "history";
  const key = `${kind}:${university.id}`;
  const expanded = state.expandedUniversityGroups.has(key);
  const parent = document.createElement(schoolCell ? "div" : "tr");
  parent.dataset.reviewSchool = university.id;
  parent.dataset.reviewKind = kind;
  parent.dataset.groupKey = key;
  parent.dataset.groupState = expanded ? "expanded" : "collapsed";
  parent.className = schoolCell
    ? "school-history-entry"
    : "review-window-heading";
  const cell = schoolCell ? parent : document.createElement("td");
  if (!schoolCell) cell.colSpan = 8;
  const toggle = makeElement("button", {
    className: schoolCell ? "school-history-toggle" : "window-group-toggle",
    text: schoolCell
      ? `${t(
          historical
            ? expanded
              ? "hideHistoricalDates"
              : "viewHistoricalDates"
            : expanded
              ? "hidePendingReviewDates"
              : "viewPendingReviewDates",
        )} (${records.length})`
      : `${schoolLabels(university, state.language).primary} · ${records.length} · ${expanded ? t("schoolGroupExpanded") : t("schoolGroupCollapsed")}`,
  });
  toggle.type = "button";
  toggle.setAttribute("aria-expanded", String(expanded));
  toggle.addEventListener("click", () => {
    if (expanded) state.expandedUniversityGroups.delete(key);
    else state.expandedUniversityGroups.add(key);
    render();
  });
  cell.appendChild(toggle);
  if (schoolCell) schoolCell.appendChild(parent);
  else {
    parent.appendChild(cell);
    tbody.appendChild(parent);
  }
  if (!expanded) return;
  const noticeRow = document.createElement("tr");
  noticeRow.className = "review-window-heading";
  const noticeCell = document.createElement("td");
  noticeCell.colSpan = 8;
  noticeCell.appendChild(
    makeElement("span", {
      className: "date-secondary",
      text: t(
        historical ? "historicalDatesNotice" : "pendingReviewDatesNotice",
      ),
    }),
  );
  noticeRow.appendChild(noticeCell);
  tbody.appendChild(noticeRow);
  const limit = cataloguePageSizes.get(key) || 20;
  records.slice(0, limit).forEach((record) => {
    const row = document.createElement("tr");
    row.className = "window-card-row review-window-row";
    row.dataset.universityId = university.id;
    row.dataset.reviewKind = kind;
    row.dataset.recordId = record.id;
    const [label, badge] = sourcePresentation(record);
    const source = document.createDocumentFragment();
    source.append(
      makeLink(sourceLinkLabel(record), record.sourceUrl, "source-link"),
      makeElement("span", { className: `source-badge ${badge}`, text: label }),
      makeElement("span", {
        className: "date-secondary",
        text: sourceEvidenceText(record),
      }),
    );
    row.append(
      makeRankCell(university.rankDisplay),
      makeCell(t("university"), makeSchoolDisplay(record, state.language)),
      makeCell(
        t("programme"),
        makeLinkedTextStack(
          programmeLabel(record.scopeId, record.program, state.language),
          record.sourceUrl,
          intakeAndRound(record),
          "program-link date-primary",
        ),
      ),
      makeCell(
        t("applicantGroup"),
        makeElement("span", {
          className: "applicant-category",
          text: applicantCategoryText(record.applicantCategories),
        }),
      ),
      makeCell(
        t("opens"),
        makeTextStack(formatDate(record.opensAt), t("lastVerifiedDates")),
      ),
      makeCell(
        t("deadline"),
        makeTextStack(formatDate(record.closesAt), t("lastVerifiedDates")),
      ),
      makeActionsCell(makeFavoriteButton(favoriteKey("window", record.id))),
      makeSourceCell(source),
    );
    tbody.appendChild(row);
  });
  if (records.length > limit) {
    const row = document.createElement("tr");
    const cell = document.createElement("td");
    cell.colSpan = 8;
    const more = makeElement("button", {
      className: "window-group-toggle",
      text: t(historical ? "reviewMore" : "pendingReviewMore"),
    });
    more.type = "button";
    more.addEventListener("click", () => {
      cataloguePageSizes.set(key, limit + 20);
      render();
    });
    cell.appendChild(more);
    row.appendChild(cell);
    tbody.appendChild(row);
  }
}

function createReviewedGroup(universities, catalogue, count) {
  const key = "deadlines";
  const byDeadline = state.boardMode === "deadline";
  const { section, tbody } = createTableSection(
    key,
    statusLabels().deadlines,
    programmeCountText(count),
    applicationColumns().map((col) => col.label || col),
    byDeadline ? "deadline-table" : "",
  );
  const byDate = (a, b) => a.closesAt.localeCompare(b.closesAt);
  for (const university of universities) {
    const programmes = catalogue.get(university.id);
    programmes.forEach(({ deadlines }) => deadlines.sort(byDate));
    programmes.sort((a, b) => byDate(a.deadlines[0], b.deadlines[0]));
  }
  if (byDeadline) {
    // Each round has its own date even when one programme spans pages.
    const rows = universities
      .flatMap((university) =>
        catalogue
          .get(university.id)
          .flatMap(({ programme, deadlines }) =>
            deadlines.map((deadline) => ({ university, programme, deadline })),
          ),
      )
      .sort((a, b) => byDate(a.deadline, b.deadline));
    const page = paginate(key, rows);
    let lastDate;
    for (const { university, programme, deadline } of page.items) {
      if (lastDate !== deadline.closesAt) {
        lastDate = deadline.closesAt;
        appendDeadlineDivider(tbody, lastDate, formatDate(lastDate));
      }
      appendDeadlineOnlyRows(tbody, university, programme, [deadline]);
    }
    section.appendChild(createPagination(key, page));
  } else {
    const page = paginate(key, universities);
    for (const university of page.items) {
      appendCatalogueRows(tbody, university, catalogue.get(university.id));
    }
    section.appendChild(createPagination(key, page));
  }
  return section;
}

function createAllSchoolsGroup(
  universities,
  records,
  pendingReviewRecords,
  historicalRecords,
  catalogue,
) {
  const byDeadline = state.boardMode === "deadline";
  const supplemental = state.status !== "all";
  const key = supplemental ? "catalogue" : "all";
  const { section, tbody } = createTableSection(
    key,
    supplemental
      ? {
          title: t("programmeCatalogue"),
          description: t("otherDatesDescription"),
        }
      : byDeadline
        ? {
            title: t("otherDatesTitle"),
            description: t("otherDatesDescription"),
          }
        : statusLabels().all,
    universityCountText(universities.length, t),
    applicationColumns(),
  );
  const groups = new Map(
    groupWindowRecordsForDisplay(records, { keyPrefix: "all" }).map((group) => [
      group.universityId,
      group,
    ]),
  );
  const pagination = paginate(
    key,
    [...universities].sort(
      (a, b) =>
        a.rankPosition - b.rankPosition || a.school.localeCompare(b.school),
    ),
  );
  pagination.items.forEach((university) => {
    const group = groups.get(university.id);
    const start = tbody.children.length;
    if (group && !byDeadline) appendUniversityRows(tbody, group, "all");
    if (!group || catalogue.has(university.id))
      appendCatalogueRows(tbody, university, catalogue.get(university.id));
    tbody.children[start].dataset.schoolId = university.id;
    const schoolReviewRecords = pendingReviewRecords.filter(
      (record) => record.universityId === university.id,
    );
    if (!group && schoolReviewRecords.length) {
      const parent = tbody.children[start];
      const opening = [...schoolReviewRecords].sort((a, b) =>
        a.opensAt.localeCompare(b.opensAt),
      )[0];
      const closing = [...schoolReviewRecords].sort((a, b) =>
        a.closesAt.localeCompare(b.closesAt),
      )[0];
      parent.dataset.recordedDates = "pending";
      parent.children[4].replaceChildren(
        makeTextStack(formatDate(opening.opensAt), t("lastVerifiedDates")),
      );
      parent.children[5].replaceChildren(
        makeTextStack(formatDate(closing.closesAt), t("lastVerifiedDates")),
      );
      parent.children[7].appendChild(
        makeElement("span", {
          className: "date-secondary",
          text: t("pendingReviewDatesDescription"),
        }),
      );
    }
    appendReviewRows(
      tbody,
      university,
      schoolReviewRecords,
      tbody.children[start].children[1],
      "pending",
    );
    appendReviewRows(
      tbody,
      university,
      historicalRecords.filter(
        (record) => record.universityId === university.id,
      ),
      tbody.children[start].children[1],
    );
  });
  section.appendChild(createPagination(key, pagination));
  return section;
}

function createUniversityGroup(universities, status = "unknown") {
  const heading = statusLabels()[status];
  const { section, tbody } = createTableSection(
    status,
    heading,
    `${universities.length} ${t("schools")}`,
    [
      { label: rankColumnLabel(), sort: "rank" },
      t("universityEntry"),
      t("mastersScope"),
      t("countries"),
      t("entryStatus"),
      t("latestCheck"),
      t("graduateApplication"),
      t("dateNotes"),
      t("schoolReviews"),
    ],
    "university-table",
  );
  const sortedUniversities = universities.sort(
    (a, b) =>
      a.rankPosition - b.rankPosition || a.school.localeCompare(b.school),
  );
  const { items, start, end, total, page, totalPages } = paginate(
    status,
    sortedUniversities,
  );
  items.forEach((university) => {
    const [statusLabel, statusClass] = directoryStatus(university);
    const [monitorLabel, monitorClass] = monitorStatus(university);
    const directUrl = university.admissionsUrl;
    const directLabel = t("applicationEntry");
    const row = document.createElement("tr");
    row.className = "university-card-row";
    row.dataset.universityId = university.id;
    const schoolText = schoolLabels(university, state.language);
    const school = makeTextStack(schoolText.primary, schoolText.secondary);
    const admissions = university.rankingOnly
      ? makeLink(t("rankingSource"), university.rankingSourceUrl, "source-link")
      : directUrl
        ? makeLink(directLabel, directUrl, "school-link")
        : makeElement("span", {
            className: "school-meta",
            text: t("programmeDirectoryRequired"),
          });
    const actions = document.createDocumentFragment();
    actions.appendChild(admissions);
    if (!university.rankingOnly) {
      actions.appendChild(
        makeLink(t("officialWebsite"), university.homepageUrl, "source-link"),
      );
    }
    actions.appendChild(
      makeFavoriteButton(favoriteKey("university", university.id)),
    );
    const [policyPrimary, policySecondary] = policyDescription(university);
    const [mastersPrimary, mastersSecondary] =
      mastersAvailabilityDescription(university);
    row.append(
      makeRankCell(university.rankDisplay),
      makeCell(t("universityEntry"), school),
      makeCell(
        t("mastersScope"),
        makeTextStack(mastersPrimary, mastersSecondary),
      ),
      makeCell(
        t("countries"),
        makeElement("span", {
          text: countryLabel(university.country, state.language),
        }),
      ),
      makeCell(
        t("entryStatus"),
        makeElement("span", {
          className: `source-badge ${statusClass}`,
          text: statusLabel,
        }),
      ),
      makeCell(
        t("latestCheck"),
        makeElement("span", {
          className: `source-badge ${monitorClass}`,
          text: monitorLabel,
        }),
      ),
      makeCell(t("graduateApplication"), actions),
      makeCell(
        t("dateNotes"),
        makeTextStack(policyPrimary, policySecondary, "date-primary"),
      ),
      makeCell(t("schoolReviews"), makeReviewButton(university)),
    );
    tbody.appendChild(row);
  });
  section.appendChild(
    createPagination(status, { start, end, total, page, totalPages }),
  );
  return section;
}

function renderCounts(
  matchingIds,
  universities,
  applicationCounts,
  pendingReviewRecords,
) {
  const allUniversityIds = new Set(matchingIds);
  for (const { id } of universities) if (id) allUniversityIds.add(id);
  const counts = {
    all: allUniversityIds.size,
    ...applicationCounts,
    exception: new Set([
      ...universities.filter(isExceptionUniversity).map((item) => item.id),
      ...pendingReviewRecords.map((record) => record.universityId),
    ]).size,
    unknown: universities.length,
  };
  if (!state.closedLoaded && !activeNonStatusFilter()) {
    counts.closed = state.closedQsUniversityCount;
  }
  Object.entries(counts).forEach(([status, count]) => {
    const node = document.getElementById(`count-${status}`);
    if (node) node.textContent = count;
  });
  const mobileOpen = document.getElementById("mobile-open-count");
  const mobileUpcoming = document.getElementById("mobile-upcoming-count");
  const heroUpcoming = document.getElementById("hero-upcoming-count");
  const heroException = document.getElementById("hero-exception-count");
  if (mobileOpen) mobileOpen.textContent = counts.open;
  if (mobileUpcoming) mobileUpcoming.textContent = counts.upcoming;
  if (heroUpcoming) heroUpcoming.textContent = counts.upcoming;
  if (heroException) heroException.textContent = counts.exception;
  return counts;
}

// Re-evaluate only at the next local day or reviewed cutoff. Lazy bundles
// may bring that boundary forward, so replace the previous timer on load.
function scheduleStatusChange() {
  clearTimeout(statusTimer);
  const now = Date.now();
  nextStatusChange = new Date(now).setHours(24, 0, 0, 0);
  for (const rows of [
    homeBoard?.rows || state.data,
    inputSlice?.rows || [],
    deadlineFilters || state.reviewedDeadlines,
  ]) {
    for (const row of rows) {
      if (!row.cutoffTime) continue;
      const cutoff = Date.parse(`${row.closesAt}T${row.cutoffTime}`);
      if (cutoff > now && cutoff < nextStatusChange) nextStatusChange = cutoff;
    }
  }
  statusTimer = setTimeout(
    refreshStatus,
    Math.max(0, nextStatusChange - Date.now()),
  );
}

function refreshStatus() {
  if (document.hidden) return;
  if (Date.now() >= nextStatusChange) {
    render();
    renderAccount();
  }
  scheduleStatusChange();
}

function render() {
  const summary = homeBoard && !activeInputSlice();
  if (
    summary &&
    state.status !== "deadlines" &&
    (state.status !== "open" ||
      activeNonStatusFilter() ||
      state.boardMode !== "school" ||
      state.favorites.size ||
      state.user)
  )
    return renderWithDetails(ensureHomeDetails());
  // Resolve the local calendar day once per synchronous render. Exact
  // cutoffs are still evaluated against the clock by getApplicationStatus.
  const today = todayUtc().getTime();
  const statusForRecord = (record) => getApplicationStatus(record, today);
  const matches = catalogueMatches();
  const baseRecords = filteredRecords(matches);
  const deadlineView = state.status === "deadlines";
  const current = [];
  const pending = [];
  const historicalRecords = [];
  const matchingIds = new Set();
  for (const record of baseRecords) {
    if (record.universityId) matchingIds.add(record.universityId);
    if (isCurrentRecord(record)) current.push(record);
    else if (requiresReview(record)) {
      if (statusForRecord(record) !== "closed") pending.push(record);
      else if (!deadlineView) historicalRecords.push(record);
    }
  }
  const pendingReviewRecords = deadlineView ? [] : pending;
  const { groups, counts } = groupApplicationsByStatus(
    current,
    statusForRecord,
  );
  const crossTab =
    state.status === "all" || hasActiveSearch() || state.favoritesOnly;
  const records = deadlineView
    ? []
    : crossTab
      ? current
      : groups[state.status] || [];
  // The default home board checks the same source/school groups it draws.
  const homeGroups = summary && !deadlineView && displayGroups("open", records);
  if (homeGroups) {
    const request = missingHomeDetails(homeGroups);
    if (request) return renderWithDetails(request);
  }
  // A collapse or newer search has already rendered. A late detail request
  // may populate the cache but must not replace that view or report an error.
  pendingHomeRender = null;
  const showCatalogue =
    deadlineView || state.status === "all" || hasActiveSearch();
  const windowFilters =
    state.intake !== "all" ||
    state.applicantCategory !== "all" ||
    state.deadlineRange !== "all" ||
    state.dateType !== "all";
  const catalogue = showCatalogue
    ? additionalProgrammes(
        matches.programmes,
        records,
        state.reviewedDeadlines.filter(matchesReviewedDeadline),
        !windowFilters && !deadlineView,
      )
    : new Map();
  const directory = directoryUniversities();
  const baseUniversities = directory.filter(
    ({ id }) =>
      catalogue.has(id) ||
      (!deadlineView && !windowFilters && matches.schoolMatches.has(id)) ||
      (state.status === "all" && matchingIds.has(id)),
  );
  const catalogueSchools = baseUniversities.filter((u) => catalogue.has(u.id));
  const catalogueCount = catalogueSchools.reduce(
    (sum, u) => sum + catalogue.get(u.id).length,
    0,
  );
  // A targeted programme query should reveal its results immediately. Keep
  // broad subject searches paginated, and honour subsequent manual collapses.
  if (
    state.search.trim() &&
    catalogueCount &&
    catalogueCount <= 20 &&
    catalogueExpandedFor !== state.search
  ) {
    catalogueExpandedFor = state.search;
    for (const { id } of catalogueSchools) {
      if (deadlineView || !matches.schoolMatches.has(id))
        state.expandedUniversityGroups.add(`catalogue:${id}`);
    }
  }
  const countDirectory =
    deadlineView && !windowFilters
      ? directory.filter(
          ({ id }) => catalogue.has(id) || matches.schoolMatches.has(id),
        )
      : baseUniversities;
  renderCounts(matchingIds, countDirectory, counts, pending);
  const deadlineCount = document.getElementById("count-deadlines");
  if (deadlineView) {
    deadlineCount.textContent = catalogueSchools.length;
  } else if (!windowFilters && !state.search.trim()) {
    const latest = state.meta.lastReviewedDeadlineBySchool;
    deadlineCount.textContent = latest
      ? directory.filter(({ id }) => {
          const end = latest[id];
          if (!end) return false;
          return end.includes("T")
            ? Date.now() < Date.parse(end)
            : daysUntil(end) >= 0;
        }).length
      : "";
  } else if (reviewedDeadlinePromise) {
    const schoolIds = new Set(directory.map(({ id }) => id));
    const available =
      !state.search.trim() && deadlineFilters
        ? deadlineFilters
        : state.reviewedDeadlines;
    const active = available.filter(
      (d) =>
        schoolIds.has(d.universityId) &&
        !d.paused &&
        !pausedProgrammeIds.has(d.programmeId) &&
        (matches.schoolMatches.has(d.universityId) ||
          matches.scopes.get(d.universityId)?.has(d.programmeId)) &&
        matchesReviewedDeadline(d) &&
        deadlineDaysRemaining(d, daysUntil(d.closesAt)) >= 0,
    );
    deadlineCount.textContent = new Set(active.map((d) => d.universityId)).size;
  } else {
    deadlineCount.textContent = "";
  }
  const exceptionUniversities = baseUniversities.filter(isExceptionUniversity);
  const showPendingReview =
    state.status === "all" ||
    state.status === "exception" ||
    hasActiveSearch() ||
    state.favoritesOnly;
  const container = document.getElementById("application-groups");
  const emptyState = document.getElementById("empty-state");
  document.body.dataset.viewStatus = state.status;
  container.replaceChildren();
  const allByDeadline =
    state.status === "all" && state.boardMode === "deadline";
  if (!deadlineView && (state.status !== "all" || allByDeadline)) {
    for (const [status, rows] of Object.entries(groups)) {
      if (!rows.length || (!crossTab && status !== state.status)) continue;
      for (const group of homeGroups || displayGroups(status, rows))
        container.appendChild(createGroup(status, group));
    }
  }
  if (deadlineView && catalogueSchools.length) {
    container.appendChild(
      createReviewedGroup(catalogueSchools, catalogue, catalogueCount),
    );
  } else if (state.status === "all" && baseUniversities.length) {
    // Keep catalogue-only schools and reviewed deadline-only facts accessible
    // after the dated sections without repeating complete windows.
    let schools = baseUniversities;
    if (allByDeadline) {
      const dated = new Set(records.map((record) => record.universityId));
      schools = schools.filter(({ id }) => !dated.has(id) || catalogue.has(id));
    }
    if (schools.length)
      container.appendChild(
        createAllSchoolsGroup(
          schools,
          records,
          allByDeadline ? [] : pendingReviewRecords,
          allByDeadline ? [] : historicalRecords,
          catalogue,
        ),
      );
  } else if (catalogueSchools.length) {
    container.appendChild(
      createAllSchoolsGroup(catalogueSchools, [], [], [], catalogue),
    );
  }
  if (
    (state.status !== "all" || allByDeadline) &&
    showPendingReview &&
    pendingReviewRecords.length
  ) {
    const { section, tbody } = createTableSection(
      "pending-review",
      {
        title: t("pendingReviewDates"),
        description: t("pendingReviewDatesDescription"),
      },
      `${pendingReviewRecords.length} ${t("windows")}`,
      applicationColumns(),
    );
    selectedDirectoryUniversities().forEach((university) =>
      appendReviewRows(
        tbody,
        university,
        pendingReviewRecords.filter(
          (record) => record.universityId === university.id,
        ),
        null,
        "pending",
      ),
    );
    container.appendChild(section);
  }
  if (
    (state.status !== "all" || allByDeadline) &&
    (hasActiveSearch() || state.favoritesOnly || allByDeadline) &&
    historicalRecords.length
  ) {
    const key = "history-results";
    const expanded = state.expandedUniversityGroups.has(key);
    const history = makeElement("section", { className: "history-results" });
    history.dataset.groupKey = key;
    history.dataset.groupState = expanded ? "expanded" : "collapsed";
    const toggle = makeElement("button", {
      className: "school-history-toggle history-results-toggle",
      text: `${t(expanded ? "hideHistoricalDates" : "viewHistoricalDates")} (${historicalRecords.length})`,
    });
    toggle.type = "button";
    toggle.setAttribute("aria-expanded", String(expanded));
    toggle.setAttribute("aria-controls", "history-results-content");
    toggle.addEventListener("click", () => {
      if (expanded) state.expandedUniversityGroups.delete(key);
      else state.expandedUniversityGroups.add(key);
      render();
      document
        .querySelector(".history-results-toggle")
        ?.focus({ preventScroll: true });
    });
    const content = makeElement("div");
    content.id = "history-results-content";
    content.hidden = !expanded;
    if (expanded) {
      const { section, tbody } = createTableSection(
        "review",
        {
          title: t("historicalDatesReview"),
          description: t("historicalDatesNotice"),
        },
        `${historicalRecords.length} ${t("windows")}`,
        applicationColumns(),
      );
      selectedDirectoryUniversities().forEach((university) =>
        appendReviewRows(
          tbody,
          university,
          historicalRecords.filter(
            (record) => record.universityId === university.id,
          ),
        ),
      );
      content.appendChild(section);
    }
    history.append(toggle, content);
    container.appendChild(history);
  }
  const pendingReviewUniversityIds = new Set(
    pendingReviewRecords.map((record) => record.universityId),
  );
  const exceptionDirectory = exceptionUniversities.filter(
    (university) => !pendingReviewUniversityIds.has(university.id),
  );
  if (state.status === "exception" && exceptionDirectory.length) {
    container.appendChild(
      createUniversityGroup([...exceptionDirectory], "exception"),
    );
  }
  const universityEntries = showPendingReview
    ? baseUniversities.filter(
        (university) =>
          matches.schoolMatches.has(university.id) &&
          !pendingReviewUniversityIds.has(university.id),
      )
    : baseUniversities;
  if (
    !deadlineView &&
    state.status !== "all" &&
    (state.status === "unknown" || hasActiveSearch()) &&
    universityEntries.length
  ) {
    container.appendChild(createUniversityGroup([...universityEntries]));
  }

  const noFavorites = state.favoritesOnly && !state.favorites.size;
  const loadingProgrammes = showCatalogue && catalogueLoading;
  emptyState.querySelector("span").hidden = Boolean(loadingProgrammes);
  emptyState.querySelector("strong").textContent = t(
    noFavorites
      ? "noFavoritesTitle"
      : loadingProgrammes
        ? "catalogueLoading"
        : "emptyTitle",
  );
  if (
    showCatalogue &&
    ((!programmeCataloguePromise && !deadlineView) || !reviewedDeadlinePromise)
  ) {
    const notice = document.getElementById("tracker-load-error");
    notice.textContent = t("catalogueLoadError");
    notice.hidden = false;
  }
  emptyState.querySelector("span").textContent = t(
    noFavorites ? "noFavoritesText" : "emptyText",
  );
  emptyState.hidden =
    (!deadlineView && !activeNonStatusFilter()) ||
    records.length > 0 ||
    (showPendingReview && pendingReviewRecords.length > 0) ||
    ((hasActiveSearch() || state.favoritesOnly) &&
      (pendingReviewRecords.length > 0 || historicalRecords.length > 0)) ||
    (state.status === "exception" && exceptionUniversities.length > 0) ||
    ((deadlineView ||
      state.status === "all" ||
      state.status === "unknown" ||
      hasActiveSearch()) &&
      baseUniversities.length > 0);
  document.querySelectorAll("[data-mobile-sort]").forEach((button) => {
    button.classList.toggle("active", button.dataset.mobileSort === state.sort);
  });
  updateResultsToolbar(
    records,
    baseUniversities,
    exceptionUniversities,
    showPendingReview ? pendingReviewRecords : [],
    catalogueCount,
  );
  updateStatusTabs();
  updateMobileFilterToggle();
  container.removeAttribute("aria-busy");
  delete document.documentElement.dataset.preview;
  // makeFavoriteButton has already applied the current state to every result.
  updateFavoriteControls({ skipResults: true });
  updateApplicationTimeline();
  if (state.favorites.size && !state.supplementLoaded) {
    // A signed-in user's favorites can arrive after the first render.
    ensureSupplement()
      .then(() => {
        updateFavoriteControls();
        updateApplicationTimeline();
      })
      .catch((error) => console.warn("Saved estimates unavailable", error));
  }
}

function syncUrl() {
  const params = new URLSearchParams();
  if (state.selectedUniversityId) {
    params.set("university", state.selectedUniversityId);
  }
  if (state.search) {
    params.set("q", state.search);
  }
  if (state.ranking !== "qs") params.set("ranking", state.ranking);
  if (state.region !== "all") params.set("region", state.region);
  if (state.country !== "all") params.set("country", state.country);
  if (state.intake !== "all") params.set("intake", state.intake);
  if (state.status !== "open") params.set("status", state.status);
  if (state.boardMode === "deadline") params.set("group", "deadline");
  if (state.sort !== "rank") params.set("sort", state.sort);
  if (state.rankLimit !== "200") params.set("rank", state.rankLimit);
  if (state.applicantCategory !== "all")
    params.set("applicant", state.applicantCategory);
  if (state.deadlineRange !== "all")
    params.set("deadline", state.deadlineRange);
  if (state.dateType !== "all") params.set("dates", state.dateType);
  if (state.favoritesOnly) params.set("saved", "1");
  history.replaceState(
    null,
    "",
    `${location.pathname}${params.size ? `?${params}` : ""}${location.hash}`,
  );
}

function loadUrlState() {
  const params = new URLSearchParams(location.search);
  const deepLink = universityDeepLink(
    location.search,
    new Set(state.universityById.keys()),
  );
  state.selectedUniversityId = deepLink.universityId;
  state.search = params.get("q") || "";
  state.ranking =
    params.get("ranking") || rankingForUniversity(state.selectedUniversityId);
  state.region = params.get("region") || "all";
  state.country = params.get("country") || "all";
  state.intake = params.get("intake") || "all";
  state.applicantCategory = params.get("applicant") || "all";
  state.deadlineRange = ["30", "90", "180"].includes(params.get("deadline"))
    ? params.get("deadline")
    : "all";
  state.status = params.get("status") || "open";
  if (
    state.status === "deadlines" &&
    ["recurring", "estimated"].includes(state.dateType)
  ) {
    state.dateType = "all";
  }
  state.boardMode = params.get("group") === "deadline" ? "deadline" : "school";
  state.sort = ["rank", "opens", "deadline"].includes(params.get("sort"))
    ? params.get("sort")
    : "rank";
  state.rankLimit = ["30", "50", "100", "150", "200"].includes(
    params.get("rank"),
  )
    ? params.get("rank")
    : params.get("top") === "100"
      ? "100"
      : "200";
  state.favoritesOnly = params.get("saved") === "1";
}

function applyUrlAction() {
  const deepLink = universityDeepLink(
    location.search,
    new Set(state.universityById.keys()),
  );
  if (deepLink.action !== "save" || !deepLink.universityId) return;
  const key = favoriteKey("university", deepLink.universityId);
  if (!location.hash.startsWith("#round-") && !state.favorites.has(key)) {
    setFavorite(key, true);
  }
  history.replaceState(
    null,
    "",
    `${location.pathname}${searchWithoutDeepLinkAction(location.search)}${location.hash}`,
  );
}

function updateFavoriteControls({ skipResults = false } = {}) {
  const count = state.favorites.size;
  document.getElementById("favorite-count").textContent = count;
  document.getElementById("favorite-tab-count").textContent = count;
  document
    .getElementById("favorites-toggle")
    .classList.toggle("active", state.favoritesOnly);
  const canLoadMore = !count || !state.closedLoaded || !state.supplementLoaded;
  document.getElementById("export-favorites").disabled = canLoadMore
    ? ![...state.favorites].some((key) => key.startsWith("window:"))
    : !state.data.some(
        (record) =>
          isCurrentRecord(record) &&
          state.favorites.has(favoriteKey("window", record.id)),
      );
  document
    .querySelectorAll(
      skipResults
        ? ".favorite-button[data-favorite-key]:not(#application-groups *)"
        : ".favorite-button[data-favorite-key]",
    )
    .forEach((button) => {
      const active = state.favorites.has(button.dataset.favoriteKey);
      button.classList.toggle("active", active);
      button.setAttribute("aria-pressed", String(active));
      button.textContent = active ? t("favorited") : t("favorite");
      button.title = active ? t("removeFavorite") : t("favorite");
    });
  const notice = document.getElementById("favorites-sync-notice");
  const message = document.getElementById("favorites-sync-message");
  const signIn = document.getElementById("favorites-sign-in");
  if (!notice || !message || !signIn) return;
  notice.hidden = count === 0;
  notice.dataset.status = state.favoriteSyncStatus;
  signIn.hidden = Boolean(state.user);
  if (!state.user) {
    message.textContent = t("favoritesStoredLocally").replace("{count}", count);
  } else if (state.favoriteSyncStatus === "error") {
    message.textContent = t("favoritesSyncError");
  } else if (
    state.favoriteSyncStatus === "pending" ||
    state.favoriteSyncStatus === "syncing"
  ) {
    message.textContent = t("favoritesSyncing");
  } else {
    message.textContent = t("favoritesSynced").replace("{count}", count);
  }
}

function updateApplicationTimeline() {
  const summary = document.getElementById("timeline-summary");
  if (!summary) return;
  if (!state.favorites.size) {
    summary.textContent = t("timelineEmpty");
    return;
  }
  const savedRecords = state.data.filter(
    (record) =>
      isCurrentRecord(record) &&
      (state.favorites.has(favoriteKey("window", record.id)) ||
        state.favorites.has(favoriteKey("university", record.universityId))),
  );
  if (!savedRecords.length) {
    summary.textContent = t("timelineEmpty");
    return;
  }
  const openingSoon = savedRecords.filter((record) => {
    const days = daysUntil(record.opensAt);
    return days >= 0 && days <= 30;
  }).length;
  const deadlinesSoon = savedRecords.filter((record) => {
    const days = deadlineDaysRemaining(record, daysUntil(record.closesAt));
    return days >= 0 && days <= 30;
  }).length;
  summary.textContent = t("timelineSummary")
    .replace("{openings}", openingSoon)
    .replace("{deadlines}", deadlinesSoon);
}

function applyStaticTranslations() {
  translateTracker(state.language);
  document.getElementById("language-toggle").textContent =
    state.language === "en" ? "中文" : "EN";
  document.getElementById("theme-toggle").textContent =
    state.theme === "dark" ? "☀" : "☾";
  document
    .getElementById("theme-toggle")
    .setAttribute(
      "aria-label",
      state.theme === "dark" ? t("switchToLight") : t("switchToDark"),
    );
  updateRankRangeOptions();
  updateAuthUi();
  updateFavoriteControls();
  document.title =
    state.language === "zh"
      ? "GradWindow · 全球主流排名前 200 硕士申请时间表"
      : "GradWindow · Global Top-200 Master's Applications";
}

function applyTheme() {
  document.documentElement.dataset.theme = state.theme;
  localStorage.setItem("gradwindow:theme", state.theme);
  const button = document.getElementById("theme-toggle");
  if (button) {
    button.textContent = state.theme === "dark" ? "☀" : "☾";
    button.setAttribute(
      "aria-label",
      state.theme === "dark" ? t("switchToLight") : t("switchToDark"),
    );
  }
  const mobileButton = document.getElementById("mobile-theme-toggle");
  if (mobileButton) {
    mobileButton.textContent =
      state.theme === "dark" ? t("switchToLight") : t("switchToDark");
  }
}

function setupSubscription() {
  const form = document.getElementById("subscribe-form");
  const button = document.getElementById("subscribe-button");
  const status = document.getElementById("subscribe-status");
  if (!form || !button || !status || form.dataset.bound === "true") return;
  form.dataset.bound = "true";
  const disclosure = form.closest("details");
  const section = document.getElementById("subscribe");
  const result = document.getElementById("subscription-result");
  const subscriptionState = new URLSearchParams(location.search).get(
    "subscription",
  );
  const confirmed = subscriptionState === "confirmed";
  const hasResult = confirmed || subscriptionState === "invalid";
  if (result && hasResult) {
    result.classList.add(confirmed ? "success" : "error");
    result.dataset.i18n = confirmed
      ? "subscriptionConfirmed"
      : "subscriptionInvalid";
    result.textContent = t(result.dataset.i18n);
  }
  function showSubscriptionLink(openForm) {
    if (location.hash !== "#subscribe") return;
    if (openForm && disclosure) disclosure.open = true;
    // The board above the anchor can grow during the first render.
    requestAnimationFrame(() => {
      if (location.hash === "#subscribe") section?.scrollIntoView();
    });
  }
  window.addEventListener("hashchange", () => showSubscriptionLink(true));
  // Confirmation links also end in #subscribe but need no second challenge.
  showSubscriptionLink(!hasResult);
  function showStatus(key, kind = "") {
    status.className = kind ? `subscribe-status ${kind}` : "subscribe-status";
    status.dataset.i18n = key;
    status.textContent = t(key);
  }
  const config = window.GRADWINDOW_CONFIG || {};
  const endpoint = String(config.subscribeUrl || "").replace(/\/$/, "");
  if (!endpoint) {
    button.disabled = true;
    showStatus("subscribeUnavailable");
    return;
  }
  button.disabled = false;
  // A visitor can open the native disclosure before the board finishes loading.
  let widget;
  const ensureWidget = () =>
    (widget ??= ensureTurnstileWidget(
      "turnstile-container",
      "turnstile-spin-v1",
    ));
  function prepareChallenge() {
    if (disclosure && !disclosure.open) return;
    ensureWidget().catch(() => showStatus("subscribeError", "error"));
  }
  disclosure?.addEventListener("toggle", prepareChallenge);
  prepareChallenge();
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    result?.remove();
    const email = document.getElementById("subscribe-email").value.trim();
    button.disabled = true;
    showStatus("subscribeSending");
    try {
      await ensureWidget();
      const challengeToken = turnstileToken("turnstile-container");
      if (config.turnstileSiteKey && !challengeToken)
        throw new Error("challenge required");
      const response = await fetch(`${endpoint}/subscribe`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email,
          language: state.language,
          consent: true,
          turnstileToken: challengeToken,
        }),
      });
      if (!response.ok) throw new Error("subscribe failed");
      form.reset();
      showStatus("subscribeSuccess", "success");
      resetTurnstileWidget("turnstile-container");
    } catch {
      showStatus("subscribeError", "error");
    } finally {
      button.disabled = false;
    }
  });
}

function updateDataNotes() {
  const dataRefreshedAt =
    state.refreshStatus?.dataRefreshedAt || state.meta.updatedAt;
  const pageCheckedAt =
    state.refreshStatus?.pageCheckedAt || state.monitorPayload?.meta?.checkedAt;
  const monitoringRunAt = state.refreshStatus?.lastSuccessfulMonitoringRun;
  document.getElementById("data-refreshed-at").textContent =
    `${t("dataRefreshedAt")} ${formatDate(dataRefreshedAt.slice(0, 10))}`;
  document.getElementById("page-checked-at").textContent = pageCheckedAt
    ? `${t("pageCheckedAt")} ${formatDate(pageCheckedAt.slice(0, 10))}`
    : `${t("pageCheckedAt")} ${t("freshnessUnavailable")}`;
  document.getElementById("monitoring-run-at").textContent = monitoringRunAt
    ? `${t("monitoringRunAt")} ${formatDate(monitoringRunAt.slice(0, 10))}`
    : `${t("monitoringRunAt")} ${t("freshnessUnavailable")}`;
  const refreshedAt = new Date(dataRefreshedAt);
  const ageHours = Math.max(
    0,
    Math.floor((Date.now() - refreshedAt.getTime()) / 3_600_000),
  );
  document.getElementById("refresh-relative").textContent =
    ageHours < 24
      ? t("updatedHoursAgo").replace("{hours}", Math.max(ageHours, 1))
      : t("updatedDaysAgo").replace("{days}", Math.floor(ageHours / 24));
  const monitoringAgeHours = monitoringRunAt
    ? Math.max(
        0,
        Math.floor(
          (Date.now() - new Date(monitoringRunAt).getTime()) / 3_600_000,
        ),
      )
    : Number.POSITIVE_INFINITY;
  const adapterHealth = state.meta.adapterHealth || {};
  const adapterHealthUpdatedAt = adapterHealth.updatedAt;
  const adapterHealthAgeHours = adapterHealthUpdatedAt
    ? Math.max(
        0,
        Math.floor(
          (Date.now() - new Date(adapterHealthUpdatedAt).getTime()) / 3_600_000,
        ),
      )
    : Number.POSITIVE_INFINITY;
  const monitoringCurrent =
    monitoringAgeHours <= 48 && adapterHealthAgeHours <= 48;
  const health = document.getElementById("monitoring-health");
  const adapterSummary = adapterHealth.summary || {};
  const totalAdapters = Number(adapterSummary.totalAdapters || 0);
  const healthyAdapters = Number(adapterSummary.healthyAdapters || 0);
  health.textContent =
    monitoringCurrent && totalAdapters
      ? t("monitoringCurrent")
          .replace("{healthy}", healthyAdapters)
          .replace("{total}", totalAdapters)
      : t("monitoringDelayed");
  health.classList.toggle("delayed", !monitoringCurrent);
  const monitorSummary = state.monitorPayload?.meta?.summary;
  document.getElementById("monitor-summary").textContent = monitorSummary
    ? ` ${monitorSummary.ok}/${monitorSummary.total} ${t("pagesAccessible")}, ${monitorSummary.blocked} ${t("pagesBlocked")}.`
    : ` ${t("monitorUnavailable")}`;
  if (state.optionalFailureCount) {
    document.getElementById("monitor-summary").textContent +=
      ` ${state.optionalFailureCount} ${t("optionalUnavailable")}.`;
  }
}

async function refreshLanguage() {
  localStorage.setItem("gradwindow:language", state.language);
  if (state.language === "zh") {
    if (homeBoard && !programmeTranslationsPromise) applyHomeLabels();
    else await ensureProgrammeTranslations();
  }
  applyStaticTranslations();
  refreshFilterOptions();
  updateDataNotes();
  renderCoverage();
  setupSubscription();
  render();
}

function setMobileNavActive(name) {
  document.querySelectorAll("[data-mobile-nav]").forEach((button) => {
    button.classList.toggle("active", button.dataset.mobileNav === name);
  });
}

function updateMobileFilterToggle() {
  const hasAdvancedFilters =
    state.applicantCategory !== "all" ||
    state.deadlineRange !== "all" ||
    state.dateType !== "all" ||
    state.rankLimit !== "200" ||
    state.favoritesOnly;
  const resultCount =
    document.getElementById("results-school-count")?.dataset.count || "0";
  updateBoardControls(t, resultCount, hasAdvancedFilters);
}

async function showSavedApplications() {
  if (state.search.trim() && !(await expandCatalogue())) return;
  const request = beginViewRequest();
  if (
    !(await loadForInteraction(ensureSavedRecords())) ||
    request !== viewRequest
  )
    return;
  if (state.status === "all" || state.status === "deadlines")
    state.status = "open";
  state.favoritesOnly = true;
  state.dateType = "all";
  document.getElementById("date-type-filter").value = state.dateType;
  state.selectedUniversityId = "";
  resetPages();
  syncUrl();
  render();
  document
    .getElementById("application-groups")
    .scrollIntoView({ behavior: "smooth", block: "start" });
}

async function activateStatus(status, focusStatus = "") {
  const request = beginViewRequest();
  if (status === "deadlines") {
    if (
      !(await loadForInteraction(ensureDeadlineView())) ||
      request !== viewRequest
    )
      return;
    if (["estimated", "recurring"].includes(state.dateType)) {
      state.dateType = "all";
      document.getElementById("date-type-filter").value = state.dateType;
    }
  } else if (status === "closed" || status === "all" || hasActiveSearch()) {
    const ready = await loadForInteraction(
      Promise.all([
        !searchBoard && ensureClosedRecords(),
        (status === "all" || hasActiveSearch()) && ensureCatalogue(),
      ]),
    );
    if (!ready || request !== viewRequest) return;
  }
  state.favoritesOnly = false;
  state.status = status;
  resetPages();
  syncUrl();
  updateStatusTabs(focusStatus);
  render();
}

async function updateProgrammeSearch(query) {
  const request = beginViewRequest();
  const form = document.getElementById("hero-search-form");
  // Give slower requests visible feedback without flashing on a cache hit.
  const feedback = setTimeout(() => {
    if (request === viewRequest) form.setAttribute("aria-busy", "true");
  }, 160);
  try {
    return await applyProgrammeSearch(query, request);
  } finally {
    clearTimeout(feedback);
    if (request === viewRequest) form.removeAttribute("aria-busy");
  }
}

async function applyProgrammeSearch(query, request) {
  const part =
    !searchBoard &&
    !state.closedLoaded &&
    state.supplementLoaded &&
    !state.selectedUniversityId &&
    state.status !== "deadlines" &&
    window.gradwindowSearchPart?.(query, inputPart || cataloguePart);
  const path = part && window.gradwindowSearchWindows?.(part);
  inputPart = path ? part : "";
  const sliced = path && (await prepareInputSlice(part, request));
  if (request !== viewRequest) return false;
  if (
    searchBoard &&
    query !== state.search &&
    (!(await prepareSearch(query, request)) || request !== viewRequest)
  )
    return false;
  state.search = query;
  resetPages();
  syncUrl();
  if (!hasActiveSearch() && !(state.status === "all" && cataloguePart)) {
    render();
    return true;
  }
  const pending =
    state.status === "deadlines"
      ? ensureDeadlineView()
      : searchBoard
        ? ensureCatalogue("", searchBoard.part)
        : sliced
          ? ensureCatalogue("", part, inputSlice.labels)
          : Promise.all([ensureClosedRecords(), ensureCatalogue()]);
  if (!searchBoard && !sliced && (!programmeIndex.size || !state.closedLoaded))
    render();
  const ready = await loadForInteraction(pending, request);
  if (request !== viewRequest) return false;
  render();
  return ready;
}

function bindEvents() {
  document.querySelectorAll("[data-board-mode]").forEach((button) => {
    button.addEventListener("click", () => {
      if (state.boardMode === button.dataset.boardMode) return;
      state.boardMode = button.dataset.boardMode;
      resetPages();
      syncUrl();
      render();
    });
  });
  document
    .getElementById("language-toggle")
    .addEventListener("click", async () => {
      state.language = state.language === "en" ? "zh" : "en";
      await refreshLanguage();
    });
  document.getElementById("theme-toggle").addEventListener("click", () => {
    state.theme = state.theme === "dark" ? "light" : "dark";
    applyTheme();
  });
  document
    .getElementById("mobile-theme-toggle")
    .addEventListener("click", () => {
      document.getElementById("theme-toggle").click();
    });
  const search = document.getElementById("hero-search-input");
  let searchTimer;
  // Warm the filter menu only for older startup files. Avoid a full load for
  // a transient M or MI on the way to MIT. Short queries still work on their
  // own and form submission always runs immediately.
  search.addEventListener("focus", () => {
    if (
      !controlsRequest &&
      !searchBoard &&
      !state.closedLoaded &&
      state.supplementLoaded &&
      state.status !== "deadlines" &&
      window.gradwindowSearchWindows
    )
      searchControls().catch(() => {}); // The actual search can retry.
  });
  bindBoardControls(t, () => {
    clearTimeout(searchTimer);
    search.value = search.value.trim();
    return updateProgrammeSearch(search.value);
  });
  search.addEventListener("compositionstart", () => clearTimeout(searchTimer));
  search.addEventListener("input", (event) => {
    clearTimeout(searchTimer);
    const value = search.value;
    if (event.isComposing) return;
    if (value === state.search) {
      inputPart = "";
      beginViewRequest();
      if (catalogueLoading) updateProgrammeSearch(value);
      return;
    }
    const preferred = inputPart || cataloguePart;
    const part = window.gradwindowSearchPart?.(value, preferred);
    const short =
      !part && value.trim().length < 3 && !state.selectedUniversityId;
    if (
      short &&
      value.length === 2 &&
      event.inputType === "insertText" &&
      event.data?.length === 1
    )
      warmSchoolSearch(value);
    const editing = event.data?.length === 1 && (part === preferred || !part);
    if (value.trim() && (short || editing) && state.status !== "deadlines") {
      beginViewRequest();
      searchTimer = setTimeout(
        () => {
          if (search.value === value) updateProgrammeSearch(value);
        },
        short ? 300 : 110,
      );
    } else updateProgrammeSearch(value);
  });
  search.addEventListener("compositionend", () => {
    clearTimeout(searchTimer);
    updateProgrammeSearch(search.value);
  });
  document
    .getElementById("ranking-filter")
    .addEventListener("change", (event) => {
      state.ranking = event.target.value;
      state.region = "all";
      state.intake = "all";
      if (state.ranking !== "qs") state.sort = "rank";
      resetPages();
      refreshFilterOptions();
      updateRankRangeOptions();
      syncUrl();
      updateStatusTabs();
      render();
    });
  document
    .getElementById("region-filter")
    .addEventListener("change", (event) => {
      state.region = event.target.value;
      refreshCountryOptions();
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("country-filter")
    .addEventListener("change", (event) => {
      state.country = event.target.value;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("intake-filter")
    .addEventListener("change", (event) => {
      state.intake = event.target.value;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("rank-range-filter")
    .addEventListener("change", (event) => {
      state.rankLimit = event.target.value;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("mobile-status")
    .addEventListener("change", async (event) => {
      const status = event.target.value;
      if (status === "saved") await showSavedApplications();
      else await activateStatus(status);
      updateStatusTabs();
    });
  document.querySelectorAll(".status-tab").forEach((button) => {
    button.addEventListener("click", async () => {
      if (button.hasAttribute("data-saved-tab")) {
        await showSavedApplications();
      } else {
        await activateStatus(button.dataset.status);
      }
    });
    button.addEventListener("keydown", async (event) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) {
        return;
      }
      event.preventDefault();
      const tabs = [
        ...document.querySelectorAll(".primary-status-tabs .status-tab"),
      ];
      const currentIndex = tabs.indexOf(button);
      const nextIndex =
        event.key === "Home"
          ? 0
          : event.key === "End"
            ? tabs.length - 1
            : (currentIndex +
                (event.key === "ArrowRight" ? 1 : -1) +
                tabs.length) %
              tabs.length;
      const nextTab = tabs[nextIndex];
      if (nextTab.hasAttribute("data-saved-tab")) {
        await showSavedApplications();
        nextTab.focus();
      } else {
        await activateStatus(nextTab.dataset.status, nextTab.dataset.status);
      }
    });
  });
  document
    .querySelectorAll(".route-filter-button[data-status]")
    .forEach((button) => {
      button.addEventListener("click", async () => {
        await activateStatus(button.dataset.status);
      });
    });
  document
    .getElementById("expand-visible-groups")
    .addEventListener("click", () => setVisibleUniversityGroups(true));
  document
    .getElementById("collapse-visible-groups")
    .addEventListener("click", () => setVisibleUniversityGroups(false));
  document
    .getElementById("favorites-toggle")
    .addEventListener("click", async () => {
      const request = beginViewRequest();
      if (
        !state.favoritesOnly &&
        (!(await loadForInteraction(ensureSavedRecords())) ||
          request !== viewRequest)
      )
        return;
      if (location.hash === "#my-account") location.hash = "application-board";
      state.favoritesOnly = !state.favoritesOnly;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("applicant-filter")
    .addEventListener("change", (event) => {
      state.applicantCategory = event.target.value;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("deadline-range-filter")
    .addEventListener("change", (event) => {
      state.deadlineRange = event.target.value;
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("date-type-filter")
    .addEventListener("change", async (event) => {
      const request = beginViewRequest();
      const value = event.target.value;
      if (value !== "official") {
        const ready = await loadForInteraction(
          Promise.all([
            ensureSupplement(),
            value === "estimated" && ensureClosedRecords(),
          ]),
        );
        if (event.target.value !== value) return;
        if (!ready || request !== viewRequest) {
          event.target.value = state.dateType;
          return;
        }
      }
      state.dateType = value;
      if (
        state.status === "deadlines" &&
        ["recurring", "estimated"].includes(value)
      ) {
        state.status = "open";
        if (hasActiveSearch()) await updateProgrammeSearch(state.search);
      }
      resetPages();
      syncUrl();
      render();
    });
  document
    .getElementById("saved-nav-link")
    .addEventListener("click", (event) => {
      event.preventDefault();
      showSavedApplications();
    });
  document.getElementById("favorites-sign-in").addEventListener("click", () => {
    openAuthPanel(t("favoritesSignInPrompt"));
  });
  document
    .getElementById("export-favorites")
    .addEventListener("click", downloadFavoriteCalendars);

  document.querySelectorAll("[data-mobile-sort]").forEach((button) => {
    button.addEventListener("click", () => {
      state.sort = button.dataset.mobileSort;
      resetPages();
      syncUrl();
      render();
    });
  });

  document.querySelectorAll("[data-mobile-nav]").forEach((button) => {
    button.addEventListener("click", async () => {
      const destination = button.dataset.mobileNav;
      const request = beginViewRequest();
      if (destination !== "profile" && location.hash === "#my-account")
        location.hash = "application-board";
      setMobileNavActive(destination);
      if (destination === "tracker") {
        if (searchBoard && !(await restoreSearchBoard(request))) return;
        state.search = "";
        state.selectedUniversityId = "";
        state.favoritesOnly = false;
        state.status = "open";
        document.getElementById("hero-search-input").value = "";
        updateStatusTabs();
        resetPages();
        syncUrl();
        render();
        document
          .getElementById("application-board")
          .scrollIntoView({ behavior: "smooth" });
      } else if (destination === "favorites") {
        if (
          !(await loadForInteraction(ensureSavedRecords())) ||
          request !== viewRequest
        )
          return;
        state.favoritesOnly = true;
        resetPages();
        syncUrl();
        render();
        document
          .getElementById("application-groups")
          .scrollIntoView({ behavior: "smooth" });
      } else if (destination === "profile") {
        openAuthPanel();
      }
    });
  });
}

async function init() {
  try {
    state.language =
      localStorage.getItem("gradwindow:language") === "zh" ? "zh" : "en";
    const savedTheme = localStorage.getItem("gradwindow:theme");
    state.theme = ["light", "dark"].includes(savedTheme)
      ? savedTheme
      : window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
    applyTheme();
    applyStaticTranslations();
    const dates = new URLSearchParams(location.search).get("dates");
    if (["official", "recurring", "estimated"].includes(dates)) {
      state.dateType = dates;
    }
    const officialOnly = state.dateType === "official";
    const payload = await loadInitialIndex(officialOnly);
    state.universities = payload.universities || [];
    state.universityById = new Map(
      state.universities.map((university) => [university.id, university]),
    );
    state.rankingPayload = payload.rankings || { rankings: {} };
    state.applicantCategoryLabels = payload.applicantCategoryLabels || {};
    state.meta = payload.meta || {};
    state.monitorPayload = state.meta.monitor || null;
    state.refreshStatus = state.meta.refreshStatus || null;
    state.optionalFailureCount = 0;
    state.officialCount = state.meta.officialCount || 0;
    state.predictionCount = state.meta.predictionCount || 0;
    state.recurringCount = state.meta.recurringCount || 0;
    state.closedQsUniversityCount = state.meta.closedQsUniversityCount || 0;
    state.data =
      payload.rows || decodeRecordBundle(payload.records, state.universities);
    state.supplementLoaded = !officialOnly && !searchBoard;
    state.favorites = loadInitialFavorites();
    loadUrlState();
    if (selectedRankingDefinition().available === false) state.ranking = "qs";
    updateRankingAvailability();
    // A shared filter can refer to an intake/category that exists only in
    // historical or projected rows. Populate those options before validation.
    const sharedFilter =
      state.intake !== "all" || state.applicantCategory !== "all";
    // A UTC build may already have archived windows still open locally.
    const { snapshotDate, preview } = document.documentElement.dataset;
    const previousDay =
      preview === "open" &&
      Date.parse(snapshotDate) - todayUtc().getTime() === 86_400_000;
    const needsHistory =
      previousDay ||
      sharedFilter ||
      state.status === "all" ||
      state.status === "closed" ||
      hasActiveSearch() ||
      state.favoritesOnly;
    await Promise.all([
      needsHistory &&
        !searchBoard &&
        state.status !== "deadlines" &&
        ensureClosedRecords(),
      state.status === "deadlines"
        ? ensureDeadlineView()
        : (state.status === "all" || hasActiveSearch()) && ensureCatalogue(),
      (sharedFilter || state.favoritesOnly) && ensureSupplement(),
    ]);

    refreshFilterOptions();
    const legacyIntake = state.intake;
    const matchingLegacyRecord = state.data.find(
      (record) => record.intake === legacyIntake,
    );
    if (matchingLegacyRecord) {
      state.intake = recordIntake(matchingLegacyRecord).key;
    }
    const allowedStatuses = new Set([
      "all",
      "open",
      "upcoming",
      "future",
      "deadlines",
      "closed",
      "exception",
      "unknown",
    ]);
    if (!allowedStatuses.has(state.status)) state.status = "open";
    if (
      state.intake !== "all" &&
      ![...document.getElementById("intake-filter").options].some(
        (option) => option.value === state.intake,
      )
    ) {
      state.intake = "all";
    }
    const search = document.getElementById("hero-search-input");
    document.getElementById("intake-filter").value = state.intake;
    document.getElementById("applicant-filter").value = state.applicantCategory;
    document.getElementById("deadline-range-filter").value =
      state.deadlineRange;
    document.getElementById("date-type-filter").value = state.dateType;
    document.getElementById("ranking-filter").value = state.ranking;
    updateRankRangeOptions();
    updateStatusTabs();
    const schoolCount = state.universities.length;
    document.getElementById("total-schools").textContent = schoolCount;
    document.getElementById("total-records").textContent =
      state.meta.trustedOfficialCount ?? state.officialCount;
    updateDataNotes();
    renderCoverage();
    setupSubscription();
    bindEvents();
    setupAccount(ensureSavedRecords);
    initAuth({
      render,
      updateFavoriteControls,
      updateReviewAuthState,
      openHome: openAccountHome,
    });
    setupAuthPanel();
    setupReviewPanel();
    setupWindowDetailPanel();
    applyUrlAction();
    trackerReady = true;
    document.addEventListener("visibilitychange", refreshStatus);
    scheduleStatusChange();
    if (search.value !== state.search)
      await updateProgrammeSearch(search.value);
    else render();
    await showLinkedRound();
    warmSchoolNames();
    if (homeBoard) watchHomeVersion(homeBoard.version);
  } catch (error) {
    const errorState = makeElement("div", { className: "empty-state" });
    errorState.append(
      makeElement("strong", { text: t("loadFailed") }),
      makeElement("span", {
        text: t("useServer"),
      }),
    );
    const container = document.getElementById("application-groups");
    container.removeAttribute("aria-busy");
    const preview = container.querySelector(".tracker-preview:not(:empty)");
    if (location.protocol !== "file:") {
      const retry = document.createElement("a");
      retry.href = location.href;
      retry.textContent = state.language === "zh" ? "重新加载" : "Retry";
      retry.onclick = (event) => {
        event.preventDefault();
        location.reload();
      };
      errorState.replaceChildren(errorState.firstChild, retry);
    }
    if (preview && document.documentElement.dataset.preview) {
      container.replaceChildren(errorState, preview);
    } else container.replaceChildren(errorState);
    console.error(error);
  }
}

if (window.gradwindowClaimTracker?.() !== false) init();
