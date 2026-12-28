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
      // Inverse of _search_id. An unmatched ID is always stored verbatim.
      if (
        Array.isArray(key) &&
        (key.length !== 2 || key.some((x) => typeof x !== "string"))
      )
        throw new Error("Invalid compressed programme ID");
      const id = Array.isArray(key)
        ? key.join(
            name
              .replace(/[^A-Za-z0-9]+/g, "-")
              .replace(/^-|-$/g, "")
              .toLowerCase(),
          )
        : key;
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
    return {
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
      ...(row[19] ? { cutoffTime: row[19] } : {}),
      ...(prerequisite ? { prerequisite } : {}),
      school: university.school || "",
      schoolZh: university.schoolZh || "",
      schoolAliasesZh: university.schoolAliasesZh || [],
      qsRank: university.qsRank || 999,
      country: university.country || "",
      region: university.region || "",
    };
  });
}
