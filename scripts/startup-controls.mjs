import { readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";

function packControls(board, controls) {
  const { prefix, universityIds, options, deadlineFilters } = controls;
  const schools = new Map(universityIds.map((id, i) => [id, i]));
  if (
    board.universities.length !== universityIds.length ||
    board.universities.some((u, i) => u.id !== universityIds[i])
  )
    throw new Error("Mismatched startup directory");

  // Reuse the board's tables without modifying the original record indexes.
  // Archived dates and deadline-only intakes can require additional values.
  const extra = {};
  const column = (name) => {
    const values = board.records.dictionaries[name];
    const positions = new Map(values.map((v, i) => [JSON.stringify(v), i]));
    extra[name] = [];
    return (value) => {
      const key = JSON.stringify(value);
      if (!positions.has(key))
        positions.set(key, values.length + extra[name].push(value) - 1);
      return positions.get(key);
    };
  };
  const term = column("intakes");
  const categories = column("categorySets");
  const status = column("statuses");
  const pack = ({
    universityId,
    intake,
    intakeDetails,
    applicantCategories,
    dataStatus,
    ...deadline
  }) => {
    if (!schools.has(universityId)) throw new Error("Unknown filter school");
    const row = [
      schools.get(universityId),
      term([intake, intakeDetails]),
      categories(applicantCategories),
      status(dataStatus),
    ];
    if (deadline.closesAt) row.push(deadline);
    return row;
  };
  return {
    version: 1,
    prefix,
    universityIds,
    extra,
    options: options.map(pack),
    deadlineFilters: deadlineFilters.map(pack),
    optionCount: options.length,
    deadlineCount: deadlineFilters.length,
  };
}

export async function addSearchControls(output, controls, packedRankings) {
  let startup;
  for (const name of ["frontend-start.json", "frontend-start-zh.json"]) {
    const path = join(output, "data", name);
    const board = JSON.parse(await readFile(path, "utf8"));
    board.searchControls = packControls(board, controls);
    // packControls verified that the schools are in the same order. Reuse
    // the search board's references, including any ranking-specific aliases.
    // v6 readers reject v7 and fall back to the unchanged public index.
    if (board.records.version !== 6) throw new Error("Unknown startup format");
    board.rankingCounts = Object.fromEntries(
      Object.entries(board.rankings.rankings).map(([key, ranking]) => [
        key,
        ranking.rows.length,
      ]),
    );
    board.rankings = packedRankings;
    board.records.version = 7;
    await writeFile(path, JSON.stringify(board));
    startup = board;
  }
  return startup;
}
