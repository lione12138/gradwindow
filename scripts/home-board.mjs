import { createHash } from "node:crypto";
import { mkdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { compact } from "./search-windows.mjs";

// Only a lone open round is displayed in detail before expanding a school.
// Keep possible singletons across the preview days. A timed round can close
// partway through any of those local days, so it cannot guarantee a sibling.
function visibleDetails(entries, snapshotDate) {
  const visible = new Set();
  for (let offset = 0; offset <= 2; offset++) {
    const date = new Date(Date.parse(snapshotDate) + offset * 86400000);
    const day = date.toISOString().slice(0, 10);
    const groups = new Map();
    for (const entry of entries) {
      const r = entry.record;
      if (r.trustStatus !== "current" || !r.opensAt || r.opensAt > day)
        continue;
      const key = r.universityId + "/" + r.dataStatus;
      if (!groups.has(key)) groups.set(key, { fixed: [], timed: [] });
      const group = groups.get(key);
      if (r.cutoffTime) {
        const end = Date.parse(r.closesAt + "T" + r.cutoffTime);
        // Across UTC+14 through UTC-12, only cutoffs inside this interval
        // can change while the visitor's calendar still shows this day.
        if (end >= date.getTime() + 36 * 3600000) group.fixed.push(entry);
        else if (end > date.getTime() - 14 * 3600000) group.timed.push(entry);
      } else if (
        r.closesAt > day ||
        (r.closesAt === day && r.deadlineSemantics !== "before")
      )
        group.fixed.push(entry);
    }
    for (const { fixed, timed } of groups.values()) {
      if (fixed.length === 1) visible.add(fixed[0]);
      if (!fixed.length) for (const entry of timed) visible.add(entry);
    }
  }
  return visible;
}

// Derive both layers from the same decoded active index. Search candidates
// also contain archived windows, which never belong to this startup file.
export async function writeHomeBoard(data, startup, windows, snapshotDate) {
  const { records, labels, ...shared } = startup;
  const { count, columns, dictionaries } = records;
  const entries = windows.entries.slice(0, count);
  if (
    !count ||
    entries.length !== count ||
    entries[0]?.bundle.rows.length !== count
  )
    throw new Error("Home and search indexes differ");
  const version = createHash("sha256")
    .update(JSON.stringify(["home-v3", snapshotDate, startup]))
    .digest("hex")
    .slice(0, 12);
  const scopes = new Map();
  let previousScope = 0;
  const scopeKeys = entries.map(({ record }) => {
    if (!scopes.has(record.scopeId)) scopes.set(record.scopeId, scopes.size);
    const scope = scopes.get(record.scopeId);
    const delta = scope - previousScope;
    previousScope = scope;
    return delta;
  });
  // The title in a collapsed row is already a link to the application.
  const urls = new Map();
  const applications = entries.map(({ record }) => {
    if (!urls.has(record.applicationUrl))
      urls.set(record.applicationUrl, urls.size);
    return urls.get(record.applicationUrl);
  });
  const groups = new Map();
  const positions = new Map(entries.map((entry, i) => [entry, i]));
  for (const entry of entries) {
    const school = entry.row[1];
    if (!groups.has(school)) groups.set(school, []);
    groups.get(school).push(entry);
  }
  const labelById = new Map(
    entries.map(({ record, row }) => [
      record.scopeId,
      labels.scopes[row[2]] || labels.other[record.scopeId],
    ]),
  );
  function details(items) {
    const translations = {};
    for (const { record } of items) {
      const id = record.scopeId;
      if (labelById.get(id)) translations[id] = labelById.get(id);
    }
    return {
      version,
      positions: items.map((e) => positions.get(e)),
      records: compact(items),
      labels: translations,
    };
  }
  const {
    dates,
    intakes,
    categorySets,
    statuses,
    deadlineSemantics,
    trustStatuses,
  } = dictionaries;
  const home = {
    ...shared,
    version,
    snapshotDate,
    records: {
      count,
      dictionaries: {
        applications: [...urls.keys()],
        dates,
        intakes,
        categorySets,
        statuses,
        deadlineSemantics,
        trustStatuses,
      },
      columns: [
        columns[1],
        scopeKeys,
        ...[3, 5, 6, 7, 12, 17, 18, 19].map(
          (i) => columns[i] || Array(count).fill(null),
        ),
        applications,
      ],
    },
    visible: details([...visibleDetails(entries, snapshotDate)]),
  };
  const dir = join(data, "home");
  await mkdir(dir, { recursive: true });
  for (const [school, rows] of groups) {
    await writeFile(
      join(dir, version + "-" + school + ".json"),
      JSON.stringify(details(rows)),
    );
  }
  await writeFile(
    join(data, "frontend-start-home-" + version + ".json"),
    JSON.stringify(home),
  );
  await writeFile(join(data, "home-version.json"), JSON.stringify({ version }));
  return version;
}
