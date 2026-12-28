import { createHash } from "node:crypto";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { build } from "esbuild";

// Every alphanumeric trigram or Han pair in a match occurs in either
// the school prefix or the programme. Hash collisions only fetch extra
// candidates. The browser still applies findProgrammes unchanged.
function parts(text, count) {
  const result = new Set();
  for (const [, key] of text.matchAll(
    /(?=([a-z0-9]{3}|[\u4e00-\u9fff]{2}))/g,
  )) {
    let n = 0;
    for (const c of key) n = (31 * n + c.charCodeAt(0)) % count;
    result.add(n);
  }
  return result;
}

function searchPart(parts, prefix, sizes, query) {
  let best = "";
  for (const i of parts(query.normalize("NFKC").toLowerCase(), sizes.length)) {
    if (sizes[i] && (!best || sizes[i] < sizes[best])) best = String(i);
  }
  return best ? prefix + best : "";
}

export async function buildSearchParts(output) {
  const data = resolve(output, "data");
  const read = async (name) =>
    JSON.parse(await readFile(resolve(data, name + ".json"), "utf8"));
  const write = (name, payload) =>
    writeFile(resolve(data, name + ".json"), JSON.stringify(payload));
  // Use the actual browser decoder and matching fields, including aliases,
  // in both language states. Do not maintain a second search vocabulary.
  const [module, index, board, translations, reviewed] = await Promise.all([
    build({
      stdin: {
        contents:
          'export * from "./programme-search.js"; export * from "./localization.js"; export * from "./frontend-data.js";',
        resolveDir: fileURLToPath(new URL("../web/", import.meta.url)),
      },
      platform: "node",
      format: "esm",
      bundle: true,
      write: false,
    }),
    read("programme-search"),
    read("frontend-index"),
    read("programme-translations"),
    read("reviewed-deadlines"),
  ]);
  const api = await import(
    "data:text/javascript;base64," +
      Buffer.from(module.outputFiles[0].contents).toString("base64")
  );
  const count = 509;
  const maxRows = 4000;
  // Keep a cached tracker from reading a different build's partial results.
  const prefix =
    "search/" +
    createHash("sha256")
      .update(
        JSON.stringify([
          index,
          translations,
          reviewed,
          board.universities.map(api.schoolText),
        ]),
      )
      .digest("hex")
      .slice(0, 12) +
    "-";
  const schools = new Map(
    board.universities.map((u) => [u.id, parts(api.schoolText(u), count)]),
  );
  const programmes = api.decodeProgrammeSearch(index);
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
  const text = (p) =>
    api.programmeSearchText(api.programmeSearchTerms(p.id, p.name).join(" "));
  const original = programmes.map(text);
  api.setProgrammeTranslations(translations);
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
      const keys = parts(original[i++] + " " + text(p), count);
      for (const key of schoolKeys) keys.add(key);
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
  // Very broad searches reuse the full index. Bound the extra site size
  // and let the head preload choose the smallest available candidate set.
  const sizes = [];
  for (const file of files) {
    file.deadlineCount = file.deadlines.length;
    if (file.count < maxRows) await write(file.part, file);
    sizes.push(file.count < maxRows ? file.count + 1 : 0);
  }
  // The filter menu must include all intakes and applicant categories,
  // even if no programme matching this particular query uses them.
  await write("search-deadlines", [...filters.values()]);
  return (
    "window.gradwindowSearchPart = (" +
    searchPart +
    ").bind(null," +
    parts +
    "," +
    JSON.stringify(prefix) +
    "," +
    JSON.stringify(sizes) +
    ");"
  );
}
