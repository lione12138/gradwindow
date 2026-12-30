import { createHash } from "node:crypto";
import { gzipSync } from "node:zlib";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";
import { indexWindows, windowPart } from "./search-windows.mjs";
import { addSearchControls } from "./startup-controls.mjs";
import { writeHomeBoard } from "./home-board.mjs";

// Every alphanumeric trigram or Han pair in a match occurs in either
// the school prefix or the programme. Hash collisions only fetch extra
// candidates. The browser still applies findProgrammes unchanged.
function parts(routing, text) {
  const result = new Set();
  for (const [, key] of text.matchAll(
    /(?=([a-z0-9]{3}|[\u4e00-\u9fff]{2}))/g,
  )) {
    if (!routing) {
      result.add(key);
      continue;
    }
    const { buckets, multiplier, direct } = routing;
    if (direct[key] !== undefined) {
      result.add(direct[key]);
      continue;
    }
    let n = 0;
    for (const c of key) n = (multiplier * n + c.charCodeAt(0)) % buckets;
    result.add(n);
  }
  return result;
}

// When every fragment of a real name maps to an oversized bucket, reserve
// its least frequent fragment. Moving that key out only shrinks other buckets.
function isolateCollisions(
  api,
  universities,
  programmes,
  texts,
  routing,
  maxRows,
) {
  const names = new Set();
  const schools = new Map();
  for (const u of universities) {
    for (const name of [u.school, u.schoolZh, ...(u.schoolAliasesZh || [])])
      if (name) names.add(name);
    schools.set(u.id, parts(null, api.schoolText(u)));
  }
  const counts = new Map();
  const sizes = new Uint32Array(
    routing.buckets + Object.keys(routing.direct).length,
  );
  const slots = new Map();
  for (const [i, p] of programmes.entries()) {
    for (const name of api.programmeSearchTerms(p.id, p.name))
      if (name !== p.id) names.add(name);
    const keys = parts(null, texts[i]);
    for (const key of schools.get(p.universityId)) keys.add(key);
    const seen = new Set();
    for (const key of keys) {
      counts.set(key, (counts.get(key) || 0) + 1);
      if (!slots.has(key)) {
        const [slot] = parts(routing, key);
        slots.set(key, slot);
      }
      seen.add(slots.get(key));
    }
    for (const slot of seen) sizes[slot]++;
  }
  const extra = new Set();
  for (const name of names) {
    const keys = [...parts(null, api.programmeSearchText(name))];
    if (
      !keys.length ||
      keys.some((key) => !slots.has(key) || sizes[slots.get(key)] < maxRows)
    )
      continue;
    const best = keys.sort((a, b) => counts.get(a) - counts.get(b))[0];
    if (counts.get(best) < maxRows && routing.direct[best] === undefined)
      extra.add(best);
  }
  let next = sizes.length;
  for (const key of [...extra].sort()) routing.direct[key] = next++;
  return next;
}

function searchPart(parts, routing, prefix, sizes, query, preferredPart) {
  let best = "";
  for (const i of parts(routing, query.normalize("NFKC").toLowerCase())) {
    if (sizes[i] && prefix + i === preferredPart) return preferredPart;
    if (sizes[i] && (!best || sizes[i] < sizes[best])) best = String(i);
  }
  return best ? prefix + best : "";
}

function searchWindows(prefix, available, part) {
  if (!part?.startsWith(prefix)) return "";
  const key = part.slice(prefix.length);
  return /^\d+$/.test(key) && available[key] === "1" ? part : "";
}

// Reference the directory only for fields actually present and identical.
// A ranking can omit an alias or use a different name for the same school.
function packSearchBoard({ rankings, options, ...board }, deadlineFilters) {
  const positions = new Map(board.universities.map((u, i) => [u.id, i]));
  const pack = (row) => {
    const index = positions.get(row.universityId);
    const school = board.universities[index];
    if (!school) return [null, row, []];
    const values = { ...row };
    delete values.universityId;
    const shared = [];
    for (const key of Object.keys(values)) {
      if (
        Object.hasOwn(school, key) &&
        JSON.stringify(school[key]) === JSON.stringify(values[key])
      ) {
        shared.push(key);
        delete values[key];
      }
    }
    return [index, values, shared];
  };
  const packed = {};
  for (const [key, ranking] of Object.entries(rankings.rankings))
    packed[key] = { ...ranking, rows: ranking.rows.map(pack) };
  // Older trackers require an options array. Use a distinct property so
  // they fall back to the full index if the two versions cross in cache.
  return {
    ...board,
    searchVersion: 1,
    rankings: { ...rankings, rankings: packed },
    optionRows: options.map(pack),
    deadlineFilters,
  };
}

export async function buildSearchParts(output, snapshotDate) {
  const data = resolve(output, "data");
  const read = async (name) =>
    JSON.parse(await readFile(resolve(data, name + ".json"), "utf8"));
  const write = (name, payload) =>
    writeFile(resolve(data, name + ".json"), JSON.stringify(payload));
  // Use the actual browser decoder and matching fields, including aliases,
  // in both language states. Do not maintain a second search vocabulary.
  const [module, index, board, closed, translations, reviewed] =
    await Promise.all([
      build({
        stdin: {
          contents:
            'export * from "./programme-search.js"; export * from "./localization.js"; export * from "./frontend-data.js"; export { acronym } from "./dom.js";',
          resolveDir: fileURLToPath(new URL("../web/", import.meta.url)),
        },
        platform: "node",
        format: "esm",
        bundle: true,
        write: false,
      }),
      read("programme-search"),
      read("frontend-index"),
      read("frontend-closed"),
      read("programme-translations"),
      read("reviewed-deadlines"),
    ]);
  const api = await import(
    "data:text/javascript;base64," +
      Buffer.from(module.outputFiles[0].contents).toString("base64")
  );
  // A short name with just one search key cannot select another bucket
  // when a frequent unrelated term collides with it. Give these keys their
  // own slots, including when they occur inside longer programme names.
  const shortNames = new Set();
  for (const school of board.universities) {
    for (const name of [
      school.school,
      school.schoolZh,
      api.acronym(school.school),
      ...(school.schoolAliasesZh || []),
    ]) {
      const key = (name || "").normalize("NFKC").toLowerCase().trim();
      if (/^(?:[a-z0-9]{3}|[\u4e00-\u9fff]{2})$/.test(key)) shortNames.add(key);
    }
  }
  // Keep the general buckets small enough for aliases and programme titles.
  // These parameters were evaluated over the directory and course names.
  const buckets = 467;
  const direct = Object.fromEntries(
    [...shortNames].sort().map((key, i) => [key, buckets + i]),
  );
  const routing = { buckets, multiplier: 295, direct };
  const keysFor = (text) => parts(routing, text);
  const maxRows = 4000;
  const programmes = api.decodeProgrammeSearch(index);
  const text = (p) =>
    api.programmeSearchText(api.programmeSearchTerms(p.id, p.name).join(" "));
  const original = programmes.map(text);
  api.setProgrammeTranslations(translations);
  const texts = programmes.map((p, i) => original[i] + " " + text(p));
  const count = isolateCollisions(
    api,
    board.universities,
    programmes,
    texts,
    routing,
    maxRows,
  );
  api.setProgrammeTranslations({});
  // Keep a cached tracker from reading a different build's partial results.
  const prefix =
    "search/" +
    createHash("sha256")
      .update(
        JSON.stringify([
          index,
          translations,
          reviewed,
          "search-with-windows-v3",
          routing,
          board,
          closed,
          board.universities.map(api.schoolText),
        ]),
      )
      .digest("hex")
      .slice(0, 12) +
    "-";
  const schools = new Map(
    board.universities.map((u) => [u.id, keysFor(api.schoolText(u))]),
  );
  const paused = new Set(
    programmes.filter((p) => p.admissionStatus === "paused").map((p) => p.id),
  );
  const deadlines = new Map();
  const filters = new Map();
  for (const { evidence, reviewedBy, opensAt, ...row } of reviewed.deadlines) {
    const {
      universityId,
      programmeId,
      applicantCategories,
      intake,
      intakeDetails,
      dataStatus,
    } = row;
    if (!deadlines.has(programmeId)) deadlines.set(programmeId, []);
    deadlines.get(programmeId).push(row);
    // Preserve unfiltered tab counts after clearing a query, including
    // time-of-day cutoffs, without transferring every programme and URL.
    const option = {
      universityId,
      applicantCategories,
      intake,
      intakeDetails,
      dataStatus,
      closesAt: row.closesAt,
      cutoffTime: row.cutoffTime,
      deadlineSemantics: row.deadlineSemantics,
      paused: paused.has(programmeId) || undefined,
    };
    filters.set(JSON.stringify(option), option);
  }
  // Index both original and translated window text.
  const windows = indexWindows(
    api,
    board,
    closed,
    translations,
    prefix,
    keysFor,
  );
  const files = Array.from({ length: count }, (_, i) => ({
    version: index.version,
    part: prefix + i,
    count: 0,
    schools: {},
    collisions: {},
    guidance: {},
    deadlines: [],
  }));
  let i = 0;
  for (const [school, rows] of Object.entries(index.schools)) {
    const schoolKeys = schools.get(school);
    if (!schoolKeys) throw new Error("Unknown search school " + school);
    for (const row of rows) {
      const p = programmes[i];
      const keys = keysFor(texts[i++]);
      for (const key of schoolKeys) keys.add(key);
      windows.link(p, keys);
      // Paused IDs also suppress matching complete windows.
      for (const key of p.admissionStatus === "paused" ? files.keys() : keys) {
        const file = files[key];
        if (file.count >= maxRows) continue;
        (file.schools[school] ??= []).push(row);
        file.count++;
        if (deadlines.has(p.id)) file.deadlines.push(...deadlines.get(p.id));
        if (index.guidance[p.id]) file.guidance[p.id] = index.guidance[p.id];
        if (index.collisions[p.id])
          file.collisions[p.id] = index.collisions[p.id];
      }
    }
  }
  await mkdir(resolve(data, "search"), { recursive: true });
  const deadlineFilters = [...filters.values()];
  const searchBoard = packSearchBoard(windows.board, deadlineFilters);
  await write("search-board", searchBoard);
  const controls = {
    prefix,
    universityIds: board.universities.map((school) => school.id),
    options: windows.board.options,
    deadlineFilters,
  };
  await write("search-controls", controls);
  const startup = await addSearchControls(
    output,
    controls,
    searchBoard.rankings,
  );
  const home = await writeHomeBoard(data, startup, windows, snapshotDate);
  // Very broad searches reuse the full index. Bound the extra site size
  // and let the head preload choose the smallest available candidate set.
  const sizes = [];
  // A two-letter prefix can warm a single small school abbreviation. Leave
  // ambiguous prefixes alone, including those with one very large option.
  const initials = new Map();
  for (const name of shortNames) {
    if (!/^[a-z]{3}$/.test(name)) continue;
    const pair = name.slice(0, 2);
    initials.set(pair, initials.has(pair) ? null : name);
  }
  const hints = {};
  const smallNames = new Map(
    [...initials]
      .filter(([, name]) => name)
      .map(([pair, name]) => [direct[name], pair]),
  );
  let available = "";
  for (const file of files) {
    file.deadlineCount = file.deadlines.length;
    const subset =
      file.count < maxRows && windowPart(api, file, windows, sizes.length);
    // The browser needs both lists to resolve inherited windows and counts.
    // Publish one versioned response for each eligible search.
    const payload = subset ? { ...file, windows: subset } : file;
    if (file.count < maxRows) await write(file.part, payload);
    if (subset) {
      const pair = smallNames.get(sizes.length);
      if (pair && gzipSync(JSON.stringify(payload)).length <= 24000)
        hints[pair] = file.part;
    }
    available += subset ? "1" : "0";
    // Prefer a key with both programmes and dates over a slightly smaller
    // catalogue which would require downloading the full board and archive.
    sizes.push(
      file.count < maxRows ? file.count + 1 + (subset ? 0 : maxRows) : 0,
    );
  }
  // The filter menu must include all intakes and applicant categories,
  // even if no programme matching this particular query uses them.
  await write("search-deadlines", deadlineFilters);
  return (
    "window.gradwindowHome = " +
    JSON.stringify(home) +
    ";" +
    "window.gradwindowSearchPart = (" +
    searchPart +
    ").bind(null," +
    parts +
    "," +
    JSON.stringify(routing) +
    "," +
    JSON.stringify(prefix) +
    "," +
    JSON.stringify(sizes) +
    ");window.gradwindowSearchWindows = (" +
    searchWindows +
    ").bind(null," +
    JSON.stringify(prefix) +
    "," +
    JSON.stringify(available) +
    ");window.gradwindowSearchHints = " +
    JSON.stringify(hints) +
    ";"
  );
}
