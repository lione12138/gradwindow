function valueAt(values, index, fallback = null) {
  return index >= 0 ? values[index] : fallback;
}

function currentGuidance(payload, today) {
  return new Map(
    Object.entries(payload.guidance || {}).filter(
      ([, item]) => item.verifiedAt <= today && today <= item.reviewThrough,
    ),
  );
}

// Inverse of _search_id. An unmatched ID is always stored verbatim.
function expandId(key, name) {
  if (!Array.isArray(key)) return key;
  if (key.length !== 2 || key.some((part) => typeof part !== "string"))
    throw new Error("Invalid compressed programme ID");
  return key.join(
    name
      .replace(/[^A-Za-z0-9]+/g, "-")
      .replace(/^-|-$/g, "")
      .toLowerCase(),
  );
}

// The optional menu is independently recoverable. Reject a partial menu or a
// different school order, leaving the board and its translations usable.
function startupControls(packed, schools, dictionaries) {
  if (!packed) return;
  try {
    const { prefix, universityIds, extra, options, deadlineFilters } = packed;
    if (
      packed.version !== 1 ||
      typeof prefix !== "string" ||
      !prefix ||
      !Array.isArray(universityIds) ||
      schools.length !== universityIds.length ||
      schools.some((u, i) => u.id !== universityIds[i]) ||
      options.length !== packed.optionCount ||
      deadlineFilters.length !== packed.deadlineCount
    )
      return;
    const column = (key) => [...dictionaries[key], ...extra[key]];
    const intakes = column("intakes");
    const categories = column("categorySets");
    const statuses = column("statuses");
    const decode = (rows, dated) =>
      rows.map((row) => {
        const [school, term, group, status, deadline] = row;
        if (
          !Array.isArray(row) ||
          row.length !== (dated ? 5 : 4) ||
          !row.slice(0, 4).every(Number.isInteger) ||
          !universityIds[school] ||
          !Array.isArray(intakes[term]) ||
          !Array.isArray(categories[group]) ||
          !statuses[status] ||
          (dated && !deadline?.closesAt)
        )
          throw new Error("Invalid search option");
        const [intake, intakeDetails] = intakes[term];
        return {
          ...deadline,
          universityId: universityIds[school],
          intake,
          intakeDetails,
          applicantCategories: categories[group],
          dataStatus: statuses[status],
        };
      });
    return {
      prefix,
      universityIds,
      options: decode(options, false),
      deadlineFilters: decode(deadlineFilters, true),
    };
  } catch {
    return undefined;
  }
}

// Restore the same rows as frontend-index before applying normal trust, date,
// filtering and display rules. Optional clock/condition fields are at the end.
export function unpackTrackerIndex(payload) {
  const {
    records,
    labels: packed,
    searchControls,
    rankingCounts,
    ...board
  } = payload;
  const { version, columns, count, dictionaries, prerequisites } = records;
  if (
    (version !== 6 && version !== 7) ||
    !Number.isSafeInteger(count) ||
    count < 0 ||
    !Array.isArray(columns) ||
    (count
      ? columns.length < 19 || columns.length > 21
      : columns.length !== 0) ||
    columns.some((column) => !Array.isArray(column) || column.length !== count)
  )
    throw new Error("Invalid startup index");
  // Unbundled and cached v6 indexes still contain complete ranking rows.
  // A partial v7 ranking must trigger the full-board fallback, not an
  // incomplete list of schools.
  if (version === 7) {
    const rankings = board.rankings.rankings;
    if (
      !rankingCounts ||
      Object.keys(rankingCounts).length !== Object.keys(rankings).length ||
      Object.entries(rankings).some(
        ([key, ranking]) => ranking.rows.length !== rankingCounts[key],
      )
    )
      throw new Error("Incomplete startup rankings");
    board.rankings = unpackSchoolRows(board).rankings;
  } else if (rankingCounts !== undefined) {
    throw new Error("Unexpected packed rankings");
  }
  const scopes = dictionaries.scopes.map(([key, kind, name]) => [
    expandId(key, name),
    kind,
    name,
  ]);
  let labels;
  if (packed) {
    if (!Array.isArray(packed.scopes) || packed.scopes.length !== scopes.length)
      throw new Error("Incomplete startup labels");
    labels = { ...packed.other };
    scopes.forEach(([key], i) => {
      if (packed.scopes[i]) labels[key] = packed.scopes[i];
    });
  }
  let scope = 0,
    application = 0,
    source = 0;
  const rows = Array.from({ length: count }, (_, i) => {
    const row = columns.map((column) => column[i]);
    row[2] = scope += row[2];
    row[8] = application += row[8];
    row[9] = source += row[9];
    while (row.length > 19 && row[row.length - 1] === null) row.pop();
    return row;
  });
  return {
    index: {
      ...board,
      records: {
        version: 5,
        prerequisites,
        dictionaries: { ...dictionaries, scopes },
        rows,
      },
    },
    labels,
    controls: startupControls(searchControls, board.universities, dictionaries),
  };
}

function unpackSchoolRows({ universities, rankings }) {
  const unpack = (packed) => {
    if (!Array.isArray(packed) || packed.length !== 3)
      throw new Error("Invalid search board row");
    const [index, values, shared] = packed;
    if (
      !values ||
      typeof values !== "object" ||
      Array.isArray(values) ||
      !Array.isArray(shared)
    )
      throw new Error("Invalid search board row");
    if (index === null && !shared.length) return values;
    const school = universities[index];
    if (!Number.isInteger(index) || !school || "universityId" in values)
      throw new Error("Invalid search board school");
    const row = { universityId: school.id, ...values };
    for (const key of shared) {
      if (
        typeof key !== "string" ||
        !Object.hasOwn(school, key) ||
        Object.hasOwn(row, key)
      )
        throw new Error("Invalid shared school field");
      row[key] = school[key];
    }
    return row;
  };
  const restored = {};
  for (const [key, ranking] of Object.entries(rankings.rankings))
    restored[key] = { ...ranking, rows: ranking.rows.map(unpack) };
  return { rankings: { ...rankings, rankings: restored }, unpack };
}

export function unpackSearchBoard(payload) {
  const { searchVersion, optionRows, ...board } = payload;
  if (searchVersion !== 1 || !Array.isArray(board.deadlineFilters))
    throw new Error("Invalid search board");
  const { rankings, unpack } = unpackSchoolRows(board);
  return {
    ...board,
    rankings,
    options: optionRows.map(unpack),
  };
}

// School summaries have no fabricated application IDs or source URLs. Only
// decoded detail rows can reach an individual round, favorite or export.
export function unpackHomeBoard(payload, version, snapshotDate) {
  const { records, visible, searchControls, rankingCounts, ...board } = payload;
  const { count, columns, dictionaries: d } = records;
  const { universities } = board;
  if (
    !version ||
    payload.version !== version ||
    payload.snapshotDate !== snapshotDate ||
    !Number.isSafeInteger(count) ||
    count < 1 ||
    universities.length !== board.meta.recordCount ||
    columns.length !== 11 ||
    Object.keys(board.rankings.rankings).length !==
      Object.keys(rankingCounts).length ||
    columns.some((c) => !Array.isArray(c) || c.length !== count) ||
    Object.entries(board.rankings.rankings).some(
      ([id, ranking]) => rankingCounts[id] !== ranking.rows.length,
    )
  )
    throw new Error("Incomplete home board");
  board.rankings = unpackSchoolRows(board).rankings;
  const [
    schools,
    scopes,
    terms,
    categories,
    opens,
    closes,
    status,
    semantics,
    trust,
    cutoffs,
    applications,
  ] = columns;
  const positions = new Map();
  let scope = 0;
  const rows = schools.map((index, i) => {
    const u = universities[index];
    const [intake, intakeDetails] = d.intakes[terms[i]];
    const row = {
      homeScope: (scope += scopes[i]),
      applicationUrl: d.applications[applications[i]],
      universityId: u.id,
      school: u.school,
      schoolZh: u.schoolZh,
      qsRank: u.qsRank || 999,
      country: u.country,
      region: u.region,
      intake,
      intakeDetails,
      applicantCategories: d.categorySets[categories[i]],
      opensAt: d.dates[opens[i]],
      closesAt: d.dates[closes[i]],
      dataStatus: d.statuses[status[i]],
      deadlineSemantics: d.deadlineSemantics[semantics[i]],
      trustStatus: d.trustStatuses[trust[i]],
      cutoffTime: cutoffs[i] || undefined,
    };
    if (
      !Number.isInteger(row.homeScope) ||
      row.homeScope < 0 ||
      !row.applicationUrl ||
      !row.opensAt ||
      !row.closesAt ||
      !row.dataStatus ||
      !row.trustStatus ||
      !row.deadlineSemantics ||
      !Array.isArray(row.applicantCategories)
    )
      throw new Error("Invalid home row");
    if (!positions.has(u.id)) positions.set(u.id, { index, slots: [] });
    positions.get(u.id).slots.push(i);
    return row;
  });
  function decode(file, school) {
    const expected = school && positions.get(school).slots;
    if (
      file.version !== version ||
      !file.labels ||
      file.records.rows.length !== file.positions.length ||
      (expected &&
        (expected.length !== file.positions.length ||
          expected.some((i, n) => file.positions[n] !== i)))
    )
      throw new Error("Mismatched home details");
    const details = decodeRecordBundle(file.records, universities);
    details.forEach((detail, n) => {
      const summary = rows[file.positions[n]];
      if (
        !detail.id ||
        !detail.scopeId ||
        detail.applicationUrl !== summary.applicationUrl ||
        !detail.sourceUrl ||
        detail.universityId !== summary.universityId ||
        detail.opensAt !== summary.opensAt ||
        detail.closesAt !== summary.closesAt ||
        detail.cutoffTime !== summary.cutoffTime ||
        detail.deadlineSemantics !== summary.deadlineSemantics ||
        detail.dataStatus !== summary.dataStatus ||
        detail.trustStatus !== summary.trustStatus
      )
        throw new Error("Incomplete home details");
    });
    return details;
  }
  const details = decode(visible);
  details.forEach((row, n) => {
    const i = visible.positions[n];
    rows[i] = { ...row, homeScope: rows[i].homeScope };
  });
  return {
    board: { ...board, rows: details },
    controls: startupControls(searchControls, universities, d),
    rows,
    version,
    labels: visible.labels,
    positions,
    decode,
  };
}

export function decodeProgrammeSearch(
  payload,
  today = new Date().toISOString().slice(0, 10),
) {
  if (payload.version !== 1) throw new Error("Unknown programme search format");
  const guidance = currentGuidance(payload, today);
  const programmes = [];
  for (const [universityId, rows] of Object.entries(payload.schools)) {
    for (const [
      name,
      key,
      programmeGroupId,
      inheritsWindowFrom,
      admissionStatus,
    ] of rows) {
      const id = expandId(key, name);
      if (!id || typeof id !== "string" || !name || typeof name !== "string")
        throw new Error("Invalid programme search row");
      programmes.push({
        id,
        universityId,
        name,
        programmeGroupId: programmeGroupId || undefined,
        inheritsWindowFrom: inheritsWindowFrom || undefined,
        admissionStatus: admissionStatus || undefined,
        guidance: guidance.get(id) || null,
        ...payload.collisions[id],
      });
    }
  }
  if (programmes.length !== payload.count)
    throw new Error("Incomplete programme search index");
  return programmes;
}

export function decodeProgrammeIndex(
  payload,
  today = new Date().toISOString().slice(0, 10),
) {
  if (payload.version !== 1) throw new Error("Unknown programme index");
  const guidance = currentGuidance(payload, today);
  return payload.rows.map((row) => ({
    id: row[0],
    universityId: payload.schools[row[1]],
    name: row[2],
    degreeType: valueAt(payload.degrees, row[3], ""),
    faculty: valueAt(payload.faculties, row[4], ""),
    sourceUrl: payload.urls[row[5]],
    applicationUrl: payload.urls[row[6]],
    programmeGroupId: row[7] || undefined,
    inheritsWindowFrom: row[8] || undefined,
    admissionStatus: row[9] || undefined,
    guidance: guidance.get(row[0]) || null,
  }));
}

export function decodeRecordBundle(bundle, universities) {
  const dictionaries = bundle?.dictionaries || {};
  // The deferred bundles and older cached files use literal ISO dates.
  const readDate = (value) =>
    typeof value === "number" ? dictionaries.dates[value] : value;
  const scopes = dictionaries.scopes || [];
  const intakes = dictionaries.intakes || [];
  const rounds = dictionaries.rounds || [];
  const categorySets = dictionaries.categorySets || [];
  const urls = dictionaries.urls || [];
  const statuses = dictionaries.statuses || [];
  const sourceCycles = dictionaries.sourceCycles || [];
  const confidences = dictionaries.confidences || [];
  const monitors = dictionaries.monitors || [];
  const deadlineSemantics = dictionaries.deadlineSemantics || [];
  const trustStatuses = dictionaries.trustStatuses || [];

  return (bundle?.rows || []).map((row) => {
    const university = universities[row[1]] || {};
    const [scopeId = "", scopeType = "institution", program = scopeId] =
      scopes[row[2]] || [];
    const [intake = "", intakeDetails = {}] = intakes[row[3]] || [];
    let id = row[0];
    if (typeof id === "number") {
      const [prefix, suffix] = dictionaries.predictionIds[id];
      id = prefix + scopeId + suffix;
    }
    const dataStatus = valueAt(statuses, row[12], "official");
    const sourceUrl = valueAt(urls, row[9], "");
    const condition = dictionaries.sourceConditions?.[row[20]];
    const prerequisite =
      dataStatus === "official" &&
      (bundle.prerequisites?.[id] ||
        (condition && sourceUrl && { ...condition, sourceUrl }));
    const record = {
      id,
      universityId: university.id || "",
      scopeId,
      scopeType,
      program,
      intake,
      intakeDetails,
      round: valueAt(rounds, row[4], ""),
      applicantCategories: valueAt(categorySets, row[5], []),
      opensAt: readDate(row[6]),
      closesAt: readDate(row[7]),
      applicationUrl: valueAt(urls, row[8], ""),
      sourceUrl,
      verifiedAt: readDate(row[10]) || undefined,
      policyCheckedAt: readDate(row[11]) || undefined,
      dataStatus,
      sourceCycle: valueAt(sourceCycles, row[13], ""),
      confidence: valueAt(confidences, row[14], ""),
      evidenceCycleCount: row[15] ?? undefined,
      sourceMonitor: valueAt(monitors, row[16], {}),
      deadlineSemantics: valueAt(deadlineSemantics, row[17], "on"),
      trustStatus: valueAt(trustStatuses, row[18], "current"),
      school: university.school || "",
      schoolZh: university.schoolZh || "",
      schoolAliasesZh: university.schoolAliasesZh || [],
      qsRank: university.qsRank || 999,
      country: university.country || "",
      region: university.region || "",
    };
    if (row[19]) record.cutoffTime = row[19];
    if (prerequisite) record.prerequisite = prerequisite;
    return record;
  });
}
