import { acronym } from "./dom.js";
import { programmeSearchTerms, programmeSearchText } from "./localization.js";

const schoolAcronyms = new Map();

function schoolAcronym(school) {
  if (!schoolAcronyms.has(school)) schoolAcronyms.set(school, acronym(school));
  return schoolAcronyms.get(school);
}

// Shared by the static search partitions and the live tracker. A window
// may name an institution or a group without a matching programme row.
export function windowSearchText(record) {
  return programmeSearchText(
    [
      record.school,
      record.schoolZh,
      ...(record.schoolAliasesZh || []),
      schoolAcronym(record.school),
      record.program,
      ...programmeSearchTerms(record.scopeId, record.program),
      record.universityId,
      record.scopeId,
      record.country,
      record.region,
    ].join(" "),
  );
}

// Directory objects are replaced when the active ranking or data changes.
// These aliases include both languages and do not use programme translations.
const schoolTerms = new WeakMap();
export function schoolText(university) {
  if (schoolTerms.has(university)) return schoolTerms.get(university);
  const text = programmeSearchText(
    [
      university.school,
      university.schoolZh,
      ...(university.schoolAliasesZh || []),
      schoolAcronym(university.school),
      university.id,
      university.country,
      university.region,
    ].join(" "),
  );
  schoolTerms.set(university, text);
  return text;
}

export function indexProgrammes(programmes) {
  const schools = new Map();
  for (const programme of programmes) {
    const id = programme.universityId;
    if (!schools.has(id)) schools.set(id, []);
    schools.get(id).push(programme);
  }
  return schools;
}

// Resolve an explicit relationship only within the programme's own university.
// A matching school name alone never assigns a school-wide date to a course.
function sharedScope(programme) {
  return programme.programmeGroupId || programme.inheritsWindowFrom;
}

export function findProgrammes(schools, index, search, textCache) {
  const query = programmeSearchText(search);
  const programmes = new Map();
  const schoolMatches = new Set();
  const scopes = new Map();
  for (const university of schools) {
    const id = university.id;
    const courses = index.get(id) || [];
    // Plain board visits need the directory, but not a normalized search
    // string for each school. The idle warm-up can fill that cache later.
    const school = query && schoolText(university);
    if (!query || school.includes(query)) {
      schoolMatches.add(id);
      if (courses.length) programmes.set(id, courses);
      continue;
    }
    if (!courses.length) continue;
    // Keep the actual programme query contiguous. A bag of words would
    // return "Data Science for Health and Social Care" for "Social Data Science".
    const phrases = [query];
    for (
      let i = query.indexOf(" ");
      i > 0 && i < school.length;
      i = query.indexOf(" ", i + 1)
    ) {
      if ((" " + school + " ").includes(" " + query.slice(0, i) + " "))
        phrases.push(query.slice(i + 1));
    }
    const matches = courses.filter((programme) => {
      if (!textCache.has(programme)) {
        textCache.set(
          programme,
          programmeSearchText(
            programmeSearchTerms(programme.id, programme.name).join(" "),
          ),
        );
      }
      const text = textCache.get(programme);
      return phrases.some((phrase) => text.includes(phrase));
    });
    if (!matches.length) continue;
    programmes.set(id, matches);
    const linked = new Set();
    for (const programme of matches) {
      if (programme.admissionStatus === "paused") continue;
      linked.add(programme.id);
      if (sharedScope(programme)) linked.add(sharedScope(programme));
    }
    scopes.set(id, linked);
  }
  return { schoolMatches, programmes, scopes };
}

// Keep reviewed partial facts independent of complete windows. Never synthesize
// a date or copy another school's facts into a programme row.
export function additionalProgrammes(
  programmes,
  records,
  deadlines,
  allowUndated,
) {
  const byProgramme = new Map();
  for (const deadline of deadlines) {
    if (deadline.dataStatus !== "deadline-only") continue;
    if (!byProgramme.has(deadline.programmeId))
      byProgramme.set(deadline.programmeId, []);
    byProgramme.get(deadline.programmeId).push(deadline);
  }
  const complete = new Map();
  for (const record of records) {
    if (!complete.has(record.universityId))
      complete.set(record.universityId, new Map());
    complete.get(record.universityId).set(record.scopeId, record);
  }
  const catalogue = new Map();
  for (const [id, courses] of programmes) {
    const scopes = complete.get(id);
    const additional = [];
    for (const programme of courses) {
      const paused = programme.admissionStatus === "paused";
      const partial = paused
        ? []
        : (byProgramme.get(programme.id) || []).filter(
            (d) => d.universityId === id,
          );
      const shared = paused ? null : scopes?.get(sharedScope(programme));
      if (
        !partial.length &&
        ((scopes?.has(programme.id) &&
          !(
            allowUndated &&
            [
              "relative-year",
              "general-calendar",
              "intake-unavailable",
              "conflicting-sources",
              "eligibility",
            ].includes(programme.guidance?.kind)
          )) ||
          (!shared && !allowUndated))
      )
        continue;
      const visible =
        programme.guidance?.deadlineId && !partial.length
          ? { ...programme, guidance: null }
          : programme;
      additional.push({ programme: visible, deadlines: partial, shared });
    }
    if (additional.length) catalogue.set(id, removeEmptyAliases(additional));
  }
  return catalogue;
}

// Legacy group membership and a new catalogue import can identify the same
// official course under different IDs. Do not merge IDs or transfer dates.
// Just omit an otherwise empty duplicate of a visible, reviewed course.
function removeEmptyAliases(entries) {
  const reviewed = entries.filter(({ deadlines, programme }) =>
    deadlines.some((deadline) => deadline.sourceUrl === programme.sourceUrl),
  );
  if (!reviewed.length) return entries;
  return entries.filter(
    ({ programme, deadlines, shared }) =>
      deadlines.length ||
      shared ||
      programme.admissionStatus ||
      programme.guidance ||
      !reviewed.some(
        ({ programme: other }) =>
          programme.sourceUrl === other.sourceUrl &&
          programme.name === other.name &&
          programme.degreeType === other.degreeType &&
          programme.faculty === other.faculty,
      ),
  );
}
