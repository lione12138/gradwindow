import { gzipSync } from "node:zlib";

// Mirror decodeRecordBundle's references. Copy every other value verbatim,
// including literal IDs, missing dates, cutoff clocks and negative sentinels.
const fields = [
  "predictionIds",
  null,
  "scopes",
  "intakes",
  "rounds",
  "categorySets",
  "dates",
  "dates",
  "urls",
  "urls",
  "dates",
  "dates",
  "statuses",
  "sourceCycles",
  "confidences",
  null,
  "monitors",
  "deadlineSemantics",
  "trustStatuses",
  null,
  "sourceConditions",
];

export function compact(candidates) {
  const dictionaries = {};
  const positions = new Map();
  for (const key of new Set(fields)) {
    if (!key) continue;
    dictionaries[key] = [];
    positions.set(key, new Map());
  }
  const prerequisites = {};
  const rows = candidates.map(({ bundle, row, record }) => {
    if (bundle.prerequisites?.[record.id])
      prerequisites[record.id] = bundle.prerequisites[record.id];
    return row.map((value, column) => {
      const key = fields[column];
      if (!key || value == null || (typeof value === "number" && value < 0))
        return value;
      // V4 archive dates are strings. Intern them in the same V5 date table
      // as the active rows, without parsing or changing their meaning.
      if (typeof value !== "number" && key !== "dates") return value;
      const item =
        typeof value === "number" ? bundle.dictionaries[key][value] : value;
      if (item === undefined)
        throw new Error("Unknown record reference " + key);
      const position = positions.get(key);
      if (!position.has(item))
        position.set(item, dictionaries[key].push(item) - 1);
      return position.get(item);
    });
  });
  return { version: 5, dictionaries, prerequisites, rows };
}

export function indexWindows(api, board, closed, translations, prefix, parts) {
  const { records, ...shared } = board;
  const options = new Map();
  const entries = [];
  const byScope = new Map();
  const scopeKey = (school, id) => school + "\0" + id;
  // Capture both vocabularies: translated aliases can also interrupt
  // a contiguous phrase from the original vocabulary.
  for (const bundle of [records, closed.records]) {
    const decoded = api.decodeRecordBundle(bundle, board.universities);
    decoded.forEach((record, i) => {
      const {
        universityId,
        intake,
        intakeDetails,
        applicantCategories,
        dataStatus,
      } = record;
      const option = {
        universityId,
        intake,
        intakeDetails,
        applicantCategories,
        dataStatus,
      };
      options.set(JSON.stringify(option), option);
      const scope = scopeKey(universityId, record.scopeId);
      if (!byScope.has(scope)) byScope.set(scope, new Set());
      entries.push({
        bundle,
        row: bundle.rows[i],
        record,
        original: api.windowSearchText(record),
        linked: byScope.get(scope),
      });
    });
  }
  api.setProgrammeTranslations(translations);
  for (const entry of entries) {
    entry.keys = parts(
      entry.original + " " + api.windowSearchText(entry.record),
    );
  }
  return {
    board: { ...shared, prefix, options: [...options.values()] },
    entries,
    translations: translations.translations || translations.items || {},
    // Match findProgrammes: a relationship is only valid within this school.
    // This selects candidates only. Browser matching and trust rules still run.
    link(programme, keys) {
      if (programme.admissionStatus === "paused") return;
      const inherited =
        programme.programmeGroupId || programme.inheritsWindowFrom;
      for (const id of [programme.id, inherited]) {
        if (!id) continue;
        const linked = byScope.get(scopeKey(programme.universityId, id));
        if (!linked) continue;
        for (const key of keys) linked.add(key);
      }
    },
  };
}

export function windowPart(api, file, windows, key) {
  const candidates = windows.entries.filter(
    (entry) => entry.keys.has(key) || entry.linked.has(key),
  );
  // Broad queries use the existing full board. Bound build and transfer cost.
  if (candidates.length > 4000) return null;
  const labels = {};
  function addLabel(id) {
    const value = windows.translations[id];
    if (!value) return;
    const zh =
      typeof value === "string"
        ? value
        : value.zh || value.labelZh || value.titleZh;
    if (zh)
      labels[id] = value.aliasesZh?.length
        ? { zh, aliasesZh: value.aliasesZh }
        : zh;
  }
  for (const programme of api.decodeProgrammeSearch(file))
    addLabel(programme.id);
  for (const entry of candidates) addLabel(entry.record.scopeId);
  const payload = {
    part: file.part,
    count: candidates.length,
    records: compact(candidates),
    labels,
  };
  return gzipSync(JSON.stringify(payload)).length <= 110_000 ? payload : null;
}
