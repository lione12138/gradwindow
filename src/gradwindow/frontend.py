from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import date, datetime, timedelta, timezone
from itertools import pairwise, zip_longest
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .catalogue_reviews import catalogue_reviews, visible_programmes
from .intakes import parse_intake_details
from .io import read_json
from .paths import (
    APPLICANT_CATEGORIES_PATH,
    APPLICATION_SOURCE_STATE_PATH,
    APPLICATIONS_PATH,
    COVERAGE_PATH,
    GLOBAL_RANKINGS_PATH,
    MONITOR_STATE_PATH,
    PREDICTIONS_PATH,
    PROGRAMME_ADAPTER_HEALTH_PATH,
    PROGRAMME_GROUPS_PATH,
    PROGRAMS_PATH,
    RECURRING_WINDOWS_PATH,
    REFRESH_STATUS_PATH,
    UNIVERSITIES_PATH,
    WINDOW_POLICIES_PATH,
)
from .programme_adapters import glasgow, kcl, tsinghua
from .programme_guidance import load_programme_guidance
from .refresh_status import published_refresh_status
from .reviewed_deadlines import explicit_hk_cutoff
from .scoped_cutoffs import scoped_cutoff, scoped_schedule
from .verified_sources import load_checks
from .window_reviews import observation_fingerprint, window_reviews

LIVE_RANKINGS = {"the", "arwu"}
UPCOMING_WINDOW_DAYS = 30


class _Dictionary:
    def __init__(self) -> None:
        self.values: list[Any] = []
        self._indexes: dict[str, int] = {}

    def add(self, value: Any) -> int:
        if value in (None, "", [], {}):
            return -1
        key = json.dumps(value, ensure_ascii=False, sort_keys=True)
        if key not in self._indexes:
            self._indexes[key] = len(self.values)
            self.values.append(value)
        return self._indexes[key]


def _application_status(record: dict, today: date) -> str:
    opens_at = date.fromisoformat(record["opensAt"])
    closes_at = date.fromisoformat(record["closesAt"])
    if today > closes_at or (
        record.get("deadlineSemantics") == "before" and today >= closes_at
    ):
        return "closed"
    if today >= opens_at:
        return "open"
    if (opens_at - today).days <= UPCOMING_WINDOW_DAYS:
        return "upcoming"
    return "future"


def _in_initial_bundle(record: dict, today: date) -> bool:
    """Keep late local cutoffs in the board until the browser can check the instant."""
    if _application_status(record, today) != "closed":
        return True
    if date.fromisoformat(record["closesAt"]) != today - timedelta(days=1):
        return False
    cutoff = _official_cutoff(record)
    if not cutoff:
        return False
    instant = datetime.fromisoformat(f"{record['closesAt']}T{cutoff}")
    return instant.astimezone(timezone.utc).date() >= today


def _trim_monitor(item: dict | None) -> dict:
    if not item:
        return {}
    return {
        key: item[key]
        for key in ("status", "changed")
        if key in item and item[key] not in (None, False, "")
    }


def _trim_policy(item: dict | None) -> dict | None:
    if not item:
        return None
    guidance = item.get("cycleGuidance") or {}
    return {
        "model": item.get("model"),
        "mastersAvailability": item.get("mastersAvailability"),
        "cycleGuidance": {
            key: guidance[key] for key in ("status", "opensText") if guidance.get(key)
        },
    }


def _trim_coverage(item: dict | None) -> dict | None:
    if not item:
        return None
    return {key: item[key] for key in ("nextAction", "windowCount") if key in item}


def _trim_rankings(payload: dict) -> dict:
    rankings: dict[str, dict] = {}
    for ranking_id, ranking in payload.get("rankings", {}).items():
        available = (
            ranking_id in LIVE_RANKINGS and ranking.get("available") is not False
        )
        rows = []
        if available:
            rows = [
                {
                    key: row[key]
                    for key in (
                        "id",
                        "universityId",
                        "school",
                        "schoolZh",
                        "schoolAliasesZh",
                        "country",
                        "region",
                        "rankPosition",
                        "rankDisplay",
                        "rankingOnly",
                        "sourceUrl",
                    )
                    if key in row
                }
                for row in ranking.get("rows", [])
            ]
        rankings[ranking_id] = {
            key: ranking[key]
            for key in ("label", "shortLabel", "edition", "sourceUrl")
            if ranking.get(key)
        }
        rankings[ranking_id]["available"] = available
        rankings[ranking_id]["rows"] = rows
    return {"rankings": rankings}


def _glasgow_round_condition(item: dict) -> dict | None:
    """Only attach restrictions retained with this particular official round."""
    proof = item.get("evidence") or ""
    if (
        item.get("dataStatus") != "official"
        or item.get("universityId") != glasgow.UNIVERSITY_ID
        or not item.get("sourceUrl", "").startswith(glasgow.CATALOG_URL)
        or glasgow.ONCE_PER_YEAR not in proof
    ):
        return None
    en = "Apply only once per programme per year, across all rounds."
    zh = "所有轮次合计，每个项目每年限申请一次。"
    text, text_zh = en, zh
    if glasgow.ATAS_OFFER in proof:
        text += " Unless exempt, apply for an ATAS certificate as soon as you receive an offer."
        text_zh += "除非符合豁免条件，收到录取后须立即申请 ATAS 证书。"
    elif glasgow.ATAS_VISA in proof:
        text += " Unless exempt, apply for an ATAS certificate before starting your studies and before applying for a visa or extension of stay."
        text_zh += "除非符合豁免条件，须在开学及申请签证或延长居留前申请 ATAS 证书。"
    return {
        "shortText": en,
        "shortTextZh": zh,
        "text": text,
        "textZh": text_zh,
        "sourceUrl": item["sourceUrl"],
    }


def official_prerequisites(applications: list[dict]) -> dict[str, dict]:
    """Bind conditions to original observations, before any display enrichment.

    Static pages pass their audit-filtered official rows. Reviews fingerprint
    the raw observation, so never add generated fields before matching it.
    """
    reviews = window_reviews(applications)
    conditions = {}
    for item in applications:
        if (
            item.get("dataStatus", "official") != "official"
            or item.get("trustStatus", "current") != "current"
            or "basedOnRecordId" in item
            or "policyCheckedAt" in item
        ):
            continue
        key = item["id"]
        review = reviews.get(key)
        if review and review.prerequisite:
            conditions[key] = review.prerequisite.model_dump(mode="json", by_alias=True)
        elif item.get("universityId") == glasgow.UNIVERSITY_ID:
            condition = _glasgow_round_condition({**item, "dataStatus": "official"})
            if condition:
                conditions[key] = condition
    return conditions


def _japan_schedule(record: dict, proof: dict) -> str:
    """Only attach an excerpt reviewed for this exact, unmodified observation."""
    if (
        proof.get("method") == "reviewed-schedule"
        and proof.get("programmeId") == record["scopeId"]
        and proof.get("universityId") == record["universityId"]
        and proof.get("sourceUrl") == record["sourceUrl"]
        and proof.get("observations", {}).get(record["id"])
        == observation_fingerprint(record)
        and len(proof.get("evidence", [])) == 1
        and proof["evidence"][0]["sourceUrl"] == record["sourceUrl"]
    ):
        return proof["evidence"][0]["excerpt"]
    return ""


def _asian_admission_cutoff(record: dict) -> str | None:
    if (
        record.get("scopeType") != "programme"
        or record.get("trustStatus", "current") != "current"
    ):
        return None
    day = date.fromisoformat(record["closesAt"])
    opening = date.fromisoformat(record["opensAt"])
    start = f"{opening:%B} {opening.day}, {opening.year}"
    end = f"{day:%B} {day.day}, {day.year}"
    clock = r"(?:[01]\d|2[0-3]):[0-5]\d"
    source = record.get("sourceUrl")
    evidence = record.get("evidence") or ""
    excerpt = record.get("_reviewedSchedule", "")
    if record["universityId"] == "national-taiwan-university-ntu":
        match = re.fullmatch(
            rf"{day.year} September Entry \(2nd Round\) for international students\. "
            rf"Applications from {clock} on {start} to ({clock}) on {end} \(Taiwan time\)\. "
            r"Check the master’s requirements for [^.]+ in the second-round directory: "
            r"https://oiasystem\.ntu\.edu\.tw/globaladmission/foreign/requirement/dept\."
            r"(?:detail/id/\w+/degree_key/M/sn/|group\.quota/id/\w+/fsemester/1/fbatch/2/degree_key/M/org_dept_id/)"
            r"[1-9]\d*\?lang=en(?: Admission is limited to the subfields listed for this round\. Check subfield eligibility before applying\.)?",
            evidence,
        )
        if (
            match
            and source
            == "https://admissions.ntu.edu.tw/apply/degree-students/international-students/"
            and record.get("round") == "International applications round 2"
            and record.get("intake") == f"September {day.year}"
            and record.get("applicantCategories") == ["international-students"]
        ):
            return match[1] + "+08:00"
    elif record["universityId"] == "the-university-of-tokyo":
        match = re.fullmatch(
            rf"January {opening.day}(?:st|nd|rd|th), {opening.year} \(from {clock} JST\) … "
            rf"February \d+(?:st|nd|rd|th), {day.year} \({clock} JST\) Deadline of Registration … "
            rf"February {day.day}(?:st|nd|rd|th), {day.year}\s*\(({clock}) JST\) Deadline of On-line Application",
            excerpt,
        )
        if (
            match
            and opening.month == 1
            and day.month == 2
            and source == f"https://www.ime.t.u-tokyo.ac.jp/Prospectus-{day.year}"
            and record.get("round") == "IME January application"
            and record.get("intake") == f"October {day.year}"
            and record.get("applicantCategories") == ["international-self-funded"]
            and f"references by February {day.day}, both at {match[1]} JST." in evidence
        ):
            return match[1] + "+09:00"
    elif (
        source == "https://admissions.g30.nagoya-u.ac.jp/admissions/graduateprograms/"
        and record.get("round") == "Round 1"
        and record.get("intake") == f"{day.year} entry"
        and record.get("applicantCategories") == ["nagoya-g30"]
        and f"The {day.year} first round closes at noon JST." in evidence
        and re.fullmatch(
            rf"1st Round … Online Application System Opens {start} at \d{{1,2}}:\d{{2}} … Application deadline {end}, at 12:00 noon",
            excerpt,
        )
    ):
        return "12:00+09:00"
    return None


def _official_cutoff(record: dict) -> str | None:
    """Read the exact local time from the reviewed column for this applicant."""
    if (
        record.get("dataStatus") != "official"
        or record.get("deadlineSemantics", "on") != "on"
    ):
        return None
    if clock := scoped_cutoff(record):
        return clock
    if record.get("universityId") in {
        "national-taiwan-university-ntu",
        "the-university-of-tokyo",
        "nagoya-university",
    }:
        return _asian_admission_cutoff(record)
    if record.get("universityId") == tsinghua.UNIVERSITY_ID:
        return tsinghua.reviewed_cutoff(record)
    if record.get("universityId") == "university-of-helsinki":
        day = date.fromisoformat(record["closesAt"])
        opening = date.fromisoformat(record["opensAt"])
        period = re.fullmatch(
            rf"Application period Begins: {opening:%d %b %Y} at (?:[01]\d|2[0-3]):[0-5]\d \(UTC\+02:00\) "
            rf"Ends: {day:%d %b %Y} at ((?:[01]\d|2[0-3]):[0-5]\d) \(UTC\+02:00\)",
            record.get("evidence") or "",
        )
        if (
            record.get("applicantCategories") == ["all"]
            and record.get("round") == "International Master's application period"
            and record.get("intake") == f"Autumn {day.year}"
            and day.month == 1
            and period
            and record.get("sourceUrl", "").startswith(
                "https://www.helsinki.fi/en/degree-programmes/"
            )
        ):
            return period[1] + "+02:00"
        return None
    if record.get("universityId") == "delft-university-of-technology":
        day = date.fromisoformat(record["closesAt"])
        text = record.get("evidence") or ""
        if (
            day.month == 4
            and record.get("intake") == f"September {day.year}"
            and record.get("sourceUrl", "").startswith(
                "https://www.tudelft.nl/en/education/programmes/masters/"
            )
            and record["sourceUrl"].endswith(
                "/admission-and-application/non-dutch-bsc-degree"
            )
            and (
                (
                    record.get("applicantCategories")
                    == ["international-diploma-eu-efta"]
                    and " EU/EFTA nationals." in text
                    and record.get("round") == "EU/EFTA MSc deadline"
                )
                or (
                    record.get("applicantCategories") == ["international-diploma"]
                    and "EU/EFTA" not in text
                    and record.get("round") == "Main MSc deadline"
                )
            )
            and text.startswith("Non-Dutch BSc degree.")
            and text.count("Deadline is ") == 1
            and f"Deadline is {day.day} April {day.year} (23:59 CEST)." in text
        ):
            return "23:59+02:00"
        return None
    if record.get("universityId") == "massachusetts-institute-of-technology-mit":
        day = date.fromisoformat(record["closesAt"])
        text = record.get("evidence") or ""
        target = rf"\b{day:%B} {day.day}, {day.year}\b"
        if (
            day.month in (1, 2)
            and record.get("applicantCategories") == ["all"]
            and record.get("round") == "Main deadline"
            and len(re.findall(target, text)) == 1
            and re.search(
                r"Application deadline: " + target + r" at 11:59 PM Eastern Time\.",
                text,
            )
        ):
            return "23:59-05:00"
        return None
    if record.get("universityId") != "city-university-of-hong-kong":
        return None
    column = {
        ("cityu-local",): ("Local", "app_deadline"),
        ("cityu-non-local",): ("Non-Local", "app_deadline_nl"),
    }.get(tuple(record.get("applicantCategories", [])))
    if not column:
        return None
    label, field = column
    day = record["closesAt"].replace("-", "/")
    times = re.findall(
        rf"(?:^|\s){label} application deadline {re.escape(day)} ((?:[01]\d|2[0-3]):[0-5]\d):00 HKT \({field}\)\.",
        record.get("evidence") or "",
    )
    return f"{times[0]}+08:00" if len(times) == 1 else None


def _compact_records(
    records: list[dict],
    university_indexes: dict[str, int],
    *,
    share_dates: bool = False,
) -> dict:
    # Only first-load bundles can change their encoding. A tab opened before
    # deployment can still request the supplement and closed rows afterwards.
    dates = _Dictionary()

    def encode_date(value: str | None) -> str | int | None:
        return dates.add(value) if share_dates and value else value

    id_parts = _Dictionary()
    scopes = _Dictionary()
    intakes = _Dictionary()
    rounds = _Dictionary()
    category_sets = _Dictionary()
    urls = _Dictionary()
    statuses = _Dictionary()
    source_cycles = _Dictionary()
    confidences = _Dictionary()
    monitors = _Dictionary()
    deadline_semantics = _Dictionary()
    trust_statuses = _Dictionary()
    source_conditions = _Dictionary()
    prerequisites = {}
    rows: list[list[Any]] = []

    for record in records:
        # Reuse the version 4 prefix/suffix encoding across all statuses.
        # Some IDs do not include the scope and must remain literal.
        identity = record["id"]
        if record.get("scopeId"):
            prefix, scope, suffix = identity.partition(record["scopeId"])
            if scope:
                identity = id_parts.add([prefix, suffix])
        rows.append(
            [
                identity,
                university_indexes[record["universityId"]],
                scopes.add(
                    [
                        record["scopeId"],
                        record["scopeType"],
                        record["program"],
                    ]
                ),
                intakes.add([record["intake"], record.get("intakeDetails") or {}]),
                rounds.add(record.get("round")),
                category_sets.add(record.get("applicantCategories") or []),
                encode_date(record["opensAt"]),
                encode_date(record["closesAt"]),
                urls.add(record.get("applicationUrl")),
                urls.add(record.get("sourceUrl")),
                encode_date(record.get("verifiedAt")),
                encode_date(record.get("policyCheckedAt")),
                statuses.add(record["dataStatus"]),
                source_cycles.add(record.get("sourceCycle")),
                confidences.add(record.get("confidence")),
                record.get("evidenceCycleCount"),
                monitors.add(record.get("sourceMonitor") or {}),
                deadline_semantics.add(record.get("deadlineSemantics") or "on"),
                trust_statuses.add(record.get("trustStatus") or "current"),
            ]
        )
        if cutoff := _official_cutoff(record):
            rows[-1].append(cutoff)
        condition = record.get("prerequisite")
        if condition and record["dataStatus"] == "official":
            # Share repeated text across rounds. Keep the source on its own
            # row and preserve ID-bound instructions from separate pages.
            if condition["sourceUrl"] == record.get("sourceUrl"):
                if not cutoff:
                    rows[-1].append(None)
                rows[-1].append(
                    source_conditions.add(
                        {k: v for k, v in condition.items() if k != "sourceUrl"}
                    )
                )
            else:
                prerequisites[record["id"]] = condition

    return {
        "version": 5 if share_dates else 4,
        "prerequisites": prerequisites,
        "dictionaries": {
            **({"dates": dates.values} if share_dates else {}),
            # Existing clients use this key for every numeric ID.
            "predictionIds": id_parts.values,
            "scopes": scopes.values,
            "intakes": intakes.values,
            "rounds": rounds.values,
            "categorySets": category_sets.values,
            "urls": urls.values,
            "statuses": statuses.values,
            "sourceCycles": source_cycles.values,
            "confidences": confidences.values,
            "monitors": monitors.values,
            "deadlineSemantics": deadline_semantics.values,
            "trustStatuses": trust_statuses.values,
            "sourceConditions": source_conditions.values,
        },
        "rows": rows,
    }


def build_programme_index(programmes: list[dict]) -> dict:
    """Public catalogue for search. Never index unapproved discovery records."""
    schools = _Dictionary()
    faculties = _Dictionary()
    degrees = _Dictionary()
    urls = _Dictionary()
    rows = []
    for programme in programmes:
        row = [
            programme["id"],
            schools.add(programme["universityId"]),
            programme["name"],
            degrees.add(programme.get("degreeType")),
            faculties.add(programme.get("faculty")),
            urls.add(programme["sourceUrl"]),
            urls.add(programme["applicationUrl"]),
        ]
        optional = [
            programme.get("programmeGroupId"),
            programme.get("inheritsWindowFrom"),
            programme.get("admissionStatus"),
        ]
        while optional and not optional[-1]:
            optional.pop()
        rows.append(row + optional)
    return {
        "version": 1,
        "schools": schools.values,
        "degrees": degrees.values,
        "faculties": faculties.values,
        "urls": urls.values,
        "rows": rows,
    }


def _search_id(pid: str, name: str) -> str | list[str]:
    """Elide a repeated title only when the literal ID can be restored exactly."""
    slug = re.sub("[^A-Za-z0-9]+", "-", name).strip("-").lower()
    if len(slug) > 4 and slug in pid:
        return pid.split(slug, 1)
    return pid


def build_programme_search(by_school: dict[str, list[dict]], guidance: dict) -> dict:
    """Fields used by findProgrammes and additionalProgrammes before expansion."""

    def alias_key(p: dict) -> tuple:
        # Matches removeEmptyAliases in programme-search.js.
        return (
            p["name"],
            p["sourceUrl"],
            p.get("degreeType") or "",
            p.get("faculty") or "",
        )

    schools = {}
    collisions = {}
    for uid, programmes in by_school.items():
        aliases = Counter(map(alias_key, programmes))
        rows = []
        for p in programmes:
            name, pid = p["name"], p["id"]
            row = [
                name,
                _search_id(pid, name),
                p.get("programmeGroupId"),
                p.get("inheritsWindowFrom"),
                p.get("admissionStatus"),
            ]
            while len(row) > 2 and not row[-1]:
                row.pop()
            rows.append(row)
            # Alias suppression compares the source, degree and faculty only
            # for identically named programmes at the same university.
            if aliases[alias_key(p)] > 1:
                collisions[pid] = {
                    "sourceUrl": p["sourceUrl"],
                    "applicationUrl": p["applicationUrl"],
                    "degreeType": p.get("degreeType") or "",
                    "faculty": p.get("faculty") or "",
                }
        if rows:
            schools[uid] = rows
    return {
        "version": 1,
        "count": sum(map(len, schools.values())),
        "schools": schools,
        "collisions": collisions,
        "guidance": guidance,
    }


def write_programme_indexes(
    tracker_dir: Path, schools: Iterable[str], programmes: list[dict], guidance: dict
) -> None:
    """Build full and single-school search from the same reviewed rows."""
    by_school = defaultdict(list)
    for programme in programmes:
        by_school[programme["universityId"]].append(programme)
    for uid in schools:
        if not re.fullmatch(r"[a-z0-9-]+", uid):
            raise ValueError(f"Invalid school catalogue identifier: {uid}")
        rows = by_school[uid]
        index = build_programme_index(rows)
        index["universityId"] = uid
        index["guidance"] = {
            p["id"]: guidance[p["id"]] for p in rows if p["id"] in guidance
        }
        write_compact_json(tracker_dir / "catalogue" / f"{uid}.json", index)
    write_compact_json(
        tracker_dir / "programme-search.json",
        build_programme_search(by_school, guidance),
    )
    write_compact_json(
        tracker_dir / "programme-index.json",
        {**build_programme_index(programmes), "guidance": guidance},
    )


def _uk_submission_time(day: date, hour: int, minute: int) -> str | None:
    try:
        zone = ZoneInfo("Europe/London")
    except ZoneInfoNotFoundError:
        return None
    instant = datetime(day.year, day.month, day.day, hour, minute, tzinfo=zone)
    return instant.isoformat(timespec="minutes").split("T")[1]


def _imperial_submission_clock(deadline: dict, passages: list[str]) -> bool:
    root = "https://www.imperial.ac.uk/business-school/study/"
    url = deadline["sourceUrl"]
    if url.startswith(root + "masters/"):
        return (
            len(passages) == 2
            and "You should submit your application by 23.59 UK time on the day of the application deadline."
            in passages
        )
    # Only the reviewed part-time MBA pages specify a clock. These records
    # also carry experience requirements and, online, term selection evidence.
    route = url.removeprefix(root + "mba/").removesuffix("/")
    clock = "All deadlines provided below are by 23:59 (UK time) on the date listed."
    return (
        route in {"executive-mba", "global-online-mba", "weekend-mba"}
        and url == f"{root}mba/{route}/"
        and deadline.get("programmeId") == f"imperial-{route}-mba"
        and deadline.get("applicantCategories") == ["does-not-require-uk-study-visa"]
        and len(passages)
        == len(deadline["evidence"])
        == (4 if route == "global-online-mba" else 3)
        and clock in passages
        and sum("Application submission" in p for p in passages) == 1
        and not any(
            re.search(r"deadline|by \d|\d[:.]\d|midnight|noon|\b[ap]m\b", p, re.I)
            for p in passages
            if p != clock
        )
    )


def _oxford_finance_clock(deadline: dict, day: date, passages: list[str]) -> bool:
    # Saïd repeats the stage numbers and UK clock for Kira and references,
    # a week after submission. Require the selected line in the continuous
    # entry schedule, not a disconnected date and a standalone header.
    programme = deadline.get("programmeId")
    if programme == "oxford-financial-economics-msc-full-time":
        route, month, stages = "msc-financial-economics", "September", 3
    elif programme == "oxford-applied-financial-economics-msc-part-time":
        route, month, stages = "msc-applied-financial-economics", "August", 5
    else:
        return False
    if len(passages) != 2 or len(deadline["evidence"]) != 2:
        return False
    line, schedule = passages
    year = day.year
    header = f"{year} entry deadlines (11.59pm UK time):"
    if not schedule.startswith(header):
        return False
    entries = schedule[len(header) :].split(" Stage ")
    if entries[0] or len(entries) != stages + 1:
        return False
    for number, entry in enumerate(entries[1:], 1):
        if not re.fullmatch(
            rf"{number}: [A-Za-z]+ \d{{1,2}} [A-Za-z]+ (?:{year - 1}|{year})", entry
        ):
            return False
    return (
        line == f"{deadline['round']}: {day:%A} {day.day} {day:%B %Y}"
        and line in {f"Stage {entry}" for entry in entries[1:]}
        and deadline.get("intake") == f"{month} {year}"
        and deadline.get("sourceUrl")
        == f"https://www.sbs.ox.ac.uk/programmes/degrees/{route}"
        and deadline.get("applicationUrl") == "https://apply.sbs.ox.ac.uk/apply/"
        and deadline.get("applicantCategories") == ["all"]
        and deadline.get("dataStatus") == "deadline-only"
        and deadline.get("deadlineSemantics") == "on"
        and bool(deadline.get("reviewedBy"))
    )


def _kcl_requirements_clock(deadline: dict, day: date) -> bool:
    """Match the final submission line to the course, start and delivery mode."""
    url = deadline["sourceUrl"]
    course = url.removesuffix("/requirements")
    match = re.fullmatch(
        re.escape(kcl.CATALOG_URL)
        + r"/([a-z0-9]+(?:-[a-z0-9]+)*-msc)(?:-mres|-pg-dip-pg-cert)?/requirements",
        url,
    )
    if (
        not match
        or deadline.get("applicationUrl") != "https://apply.kcl.ac.uk/"
        or deadline.get("dataStatus") != "deadline-only"
        or deadline.get("deadlineSemantics") != "on"
        or not deadline.get("reviewedBy")
    ):
        return False
    # Joint course pages may list other awards after MSc. The catalogue
    # title can use an ampersand where the URL spells out "and".
    path = course.removeprefix("https://www.kcl.ac.uk")
    slug = match[1]
    alias = kcl.PROGRAMME_ID_ALIASES.get(path)
    ids = {alias} if alias else {f"kcl-{slug}", "kcl-" + slug.replace("-and-", "-")}
    if deadline.get("programmeId") not in ids:
        return False

    proof = deadline["evidence"]
    if len(proof) not in (2, 3) or proof[0]["sourceUrl"] != url:
        return False
    # A January start needs its own intake section on the requirements page.
    # The programme's September entry metadata cannot identify that cohort.
    intake = deadline.get("intake")
    entry = (proof[1]["sourceUrl"], proof[1]["excerpt"])
    if intake == f"September {day.year}" and day.month < 9:
        allowed = {(course, f'"entryTitle":"{intake}"')}
    elif intake == f"January {day.year + 1}" and day.month > 9:
        allowed = set()
    else:
        return False
    allowed.add((url, f"{intake} intake We will open applications for {intake}"))
    if entry not in allowed:
        return False

    modes = {
        "Final application deadline": ("",),
        "Full-time final application deadline": ("Full-time MSc",),
        "On-campus final application deadline": (
            "Face-to-face (Full-time)",
            "Face-to-face (Full-time/Part-time) – MSc, PGDip and PGCert",
        ),
        "Distance learning final application deadline": (
            "Distance Learning Our first application deadline",
            "Distance Learning (Full-time/Part-time) – MSc Only Our first application deadline",
        ),
    }
    mode = ""
    if len(proof) == 3:
        if proof[2]["sourceUrl"] != url or not proof[2]["excerpt"]:
            return False
        mode = proof[2]["excerpt"]
    if mode not in modes.get(deadline["round"], ()):
        return False
    audience = tuple(deadline.get("applicantCategories", ()))
    if mode.startswith("Distance Learning"):
        label = "The final application deadline is on" if audience == ("all",) else None
    else:
        label = {
            ("uk-overseas-fee-status",): "Overseas (international) fee status:",
            ("uk-home-fee-status",): "Home fee status:",
        }.get(audience)
    return label is not None and proof[0]["excerpt"] == (
        f"{label} {day.day} {day:%B %Y} (23:59 UK time)"
    )


def _reviewed_cutoff(deadline: dict) -> str | None:
    """Expose an instant only for unambiguous, reviewed date and zone wording."""
    if deadline.get("deadlineSemantics") == "before" or not deadline.get("evidence"):
        return None
    if clock := scoped_cutoff(deadline):
        return clock
    day = date.fromisoformat(deadline["closesAt"])
    if deadline.get("universityId") == kcl.UNIVERSITY_ID and (
        deadline["sourceUrl"].endswith("/requirements")
        or deadline.get("applicationUrl") == "https://apply.kcl.ac.uk/"
    ):
        if _kcl_requirements_clock(deadline, day):
            return _uk_submission_time(day, 23, 59)
        return None
    target = rf"\b{day:%B} 0?{day.day}, {day.year}\b"
    passages = [
        " ".join(entry["excerpt"].split())
        for entry in deadline["evidence"]
        if entry["sourceUrl"] == deadline["sourceUrl"]
    ]
    # Multiple mentions can carry different cutoffs for different applicants.
    if explicit_hk_cutoff(deadline):
        return "23:59+08:00"
    uk_date = rf"\b0?{day.day} {day:%B} {day.year}\b"
    if (
        deadline.get("universityId") == "imperial-college-london"
        and _imperial_submission_clock(deadline, passages)
        and re.fullmatch(r"Round [1-9]\d*", deadline["round"])
        and any(
            re.fullmatch(
                rf"Admissions {deadline['round'].lower()} for {re.escape(deadline['intake'])} "
                rf"entry (?:Open )?Application submission {uk_date}",
                p,
            )
            for p in passages
        )
    ):
        return _uk_submission_time(day, 23, 59)
    if deadline.get("universityId") == "university-of-oxford" and _oxford_finance_clock(
        deadline, day, passages
    ):
        return _uk_submission_time(day, 23, 59)
    if (
        deadline.get("universityId") == "university-of-oxford"
        and deadline["round"] == "Final application deadline"
        and deadline.get("programmeId", "").endswith("-full-time")
        and deadline.get("intake") == f"October {day.year}"
        and len(passages) == 1
        and re.fullmatch(
            rf"Full time\. 12:00 midday UK time on {uk_date}\. "
            rf"Final application deadline for entry in {day.year}-{(day.year + 1) % 100:02}\.?",
            passages[0],
        )
    ):
        return _uk_submission_time(day, 12, 0)
    if (
        deadline.get("universityId") == "delft-university-of-technology"
        and day.month == 4
        and len(passages) == 1
        and len(re.findall(uk_date, passages[0])) == 1
        and re.search(rf"Deadline is {uk_date} \(23:59 CEST\)", passages[0])
    ):
        return "23:59+02:00"
    if (
        deadline["round"]
        in {"First application deadline", "Final application deadline"}
        and sum(len(re.findall(uk_date, p, re.I)) for p in passages) == 1
        and any(
            re.search(
                re.escape(deadline["round"]) + rf" is on {uk_date} \(23:59 UK time\)",
                p,
                re.I,
            )
            for p in passages
        )
    ):
        return _uk_submission_time(day, 23, 59)
    if sum(len(re.findall(target, text, re.I)) for text in passages) != 1:
        return None
    # Restrict PT/ET conversion to winter. Never guess whether EST on
    # a summer deadline was intended to mean Eastern daylight time.
    if day.month in (1, 2):
        if (
            deadline.get("universityId") == "massachusetts-institute-of-technology-mit"
            and deadline.get("programmeId")
            == "mit-sloan-master-of-science-in-management-studies-masters"
            and deadline["sourceUrl"]
            == "https://mitsloan.mit.edu/msms/master-science-management-studies/admissions"
            and deadline.get("dataStatus") == "deadline-only"
            and deadline.get("reviewedBy")
            and deadline.get("applicantCategories") == ["mit-sloan-msms-partner"]
            and deadline["round"] == "Application deadline"
            and deadline.get("intake") == str(day.year)
            and len(passages) == 1
            and re.search(
                rf"Deadline Decision date {target} April {day.year} "
                r"All applications should be received by 3:00 pm EST on the deadline date\.",
                passages[0],
            )
        ):
            return "15:00-05:00"
        if any(
            re.search(r"\b3:00 p\.m\. E(?:S)?T on the deadline date\.", text, re.I)
            for text in passages
        ):
            return "15:00-05:00"
        timed = set()
        for entry in deadline["evidence"]:
            text = " ".join(entry["excerpt"].split())
            if len(re.findall(target, text, re.I)) != 1:
                continue
            if deadline["round"] == "Main deadline" and re.search(
                rf"\bThe application deadline is {target}, at 11:59 PM ET\.",
                text,
            ):
                timed.add("23:59-05:00")
            if re.search(
                target
                + r"(?: \([A-Za-z]+\))? (?:at )?\(?11:59 ?p\.?m\.? \(?(?:Pacific Time|PST|PT)\b",
                text,
                re.I,
            ):
                timed.add("23:59-08:00")
            if re.search(
                target
                + r" \(by 11:59 PM PST\): "
                + re.escape(deadline["round"])
                + r"\b",
                text,
                re.I,
            ):
                timed.add("23:59-08:00")
            if re.search(
                re.escape(deadline["round"])
                + rf": {target} (?:at ){{1,2}}11:59 PM Eastern Time\b",
                text,
                re.I,
            ):
                timed.add("23:59-05:00")
        if len(timed) == 1:
            return timed.pop()
    # Some programmes put the mode in a separate tab or state the time
    # directly after the date. Match the exact round and any named audience.
    label = re.escape(deadline["round"])
    if deadline["round"].startswith("Full-time ") and re.search(
        r"[?&]mode=FT(?:&|$)", deadline["sourceUrl"]
    ):
        label = r"(?:Full-time )?" + re.escape(deadline["round"][10:])
    audience = {
        ("all",): "Non-local applicants and Local applicants",
        ("hku-local",): "Local applicants",
        ("hku-non-local",): "Non-local applicants",
    }.get(tuple(deadline.get("applicantCategories", ())))
    qualifier = rf"(?:{audience}: )?" if audience else ""
    prefix = rf"(?<![\w-]){label}(?: Application Deadline)?: {qualifier}"
    pattern = (
        prefix + rf"(?:12:00 noon \(GMT \+8\), {target}|{target} \(12:00 noon GMT\+8\))"
    )
    if any(re.search(pattern, text, re.I) for text in passages):
        return "12:00+08:00"
    return None


def _last_reviewed_deadlines(deadlines: list[dict], programs: dict) -> dict[str, str]:
    latest = {}
    for item in deadlines:
        if programs[item["programmeId"]].get("admissionStatus") == "paused":
            continue
        uid = item["universityId"]
        last = date.fromisoformat(item["closesAt"])
        if item.get("deadlineSemantics") == "before":
            last -= timedelta(days=1)
        day = last.isoformat()
        # An untimed deadline keeps the school visible for the entire day.
        previous = latest.get(uid, "")
        if previous[:10] > day or previous == day:
            continue
        cutoff = _reviewed_cutoff(item)
        if (
            cutoff
            and previous[:10] == day
            and datetime.fromisoformat(previous)
            >= datetime.fromisoformat(f"{day}T{cutoff}")
        ):
            continue
        latest[uid] = f"{day}T{cutoff}" if cutoff else day
    return latest


def build_deadline_index(deadlines: list[dict], programs: dict, guidance: dict) -> dict:
    """Keep the deadline-only view independent of the much larger catalogue."""
    ids = {record["programmeId"] for record in deadlines}
    index = build_programme_index([programs[pid] for pid in sorted(ids)])
    index["guidance"] = {pid: item for pid, item in guidance.items() if pid in ids}
    rows = []
    for deadline in deadlines:
        label = deadline["intake"]
        details = parse_intake_details(label.replace("–", "-"))
        row = {**deadline, "intakeDetails": {**details, "label": label}}
        if cutoff := _reviewed_cutoff(deadline):
            row["cutoffTime"] = cutoff
        rows.append(row)
    return {"deadlines": rows, "programmeIndex": index}


def build_frontend_payloads(
    today: date | None = None,
    *,
    published_audit: dict | None = None,
    tracker_dir: Path | None = None,
    reviewed_deadlines: list[dict] | None = None,
) -> tuple[dict, dict, dict[str, dict]]:
    today = today or date.today()
    applications_payload = read_json(APPLICATIONS_PATH)
    universities_payload = read_json(UNIVERSITIES_PATH)
    predictions_payload = read_json(PREDICTIONS_PATH)
    recurring_payload = read_json(RECURRING_WINDOWS_PATH)
    programs_payload = read_json(PROGRAMS_PATH)
    groups_payload = read_json(PROGRAMME_GROUPS_PATH)
    policies_payload = read_json(WINDOW_POLICIES_PATH)
    coverage_payload = read_json(COVERAGE_PATH)
    monitor_payload = read_json(MONITOR_STATE_PATH)
    adapter_health_payload = read_json(
        PROGRAMME_ADAPTER_HEALTH_PATH,
        {"meta": {}},
    )
    source_monitor_payload = read_json(APPLICATION_SOURCE_STATE_PATH)
    refresh_payload = published_refresh_status(
        read_json(REFRESH_STATUS_PATH, {}),
        applications_payload,
        monitor_payload,
        source_monitor_payload,
    )
    rankings_payload = read_json(GLOBAL_RANKINGS_PATH)
    categories_payload = read_json(APPLICANT_CATEGORIES_PATH)
    trust_statuses = (published_audit or {}).get("recordTrustStatuses", {})
    corroborated = (published_audit or {}).get("corroboratedSources", {})

    programs = {item["id"]: item for item in programs_payload.get("programs", [])}
    groups = {item["id"]: item for item in groups_payload.get("groups", [])}
    policies = {
        item["universityId"]: item for item in policies_payload.get("policies", [])
    }
    coverage = {
        item["universityId"]: item for item in coverage_payload.get("universities", [])
    }
    university_monitors = monitor_payload.get("universities", {})
    source_monitors = source_monitor_payload.get("applications", {})

    universities = []
    for item in universities_payload["universities"]:
        if item.get("undergraduateOnly"):
            continue
        university = {
            key: item[key]
            for key in (
                "id",
                "school",
                "schoolZh",
                "schoolAliasesZh",
                "country",
                "region",
                "qsPosition",
                "qsRank",
                "rankDisplay",
                "admissionsDiscovery",
                "admissionsUrl",
                "homepageUrl",
            )
            if key in item
        }
        university["monitor"] = _trim_monitor(university_monitors.get(item["id"]))
        university["windowPolicy"] = _trim_policy(policies.get(item["id"]))
        university["coverage"] = _trim_coverage(coverage.get(item["id"]))
        universities.append(university)

    university_indexes = {item["id"]: index for index, item in enumerate(universities)}

    enriched_records: list[dict] = []
    prerequisites = official_prerequisites(applications_payload.get("applications", []))
    schedule_checks = load_checks() if applications_payload.get("applications") else {}
    detail_records: dict[str, list[dict]] = defaultdict(list)
    collections = (
        (applications_payload.get("applications", []), "official"),
        (recurring_payload.get("recurringWindows", []), "recurring"),
        (predictions_payload.get("predictions", []), "predicted"),
    )
    for records, data_status in collections:
        for item in records:
            record = {
                **item,
                "dataStatus": data_status,
                "trustStatus": (
                    trust_statuses.get(item["id"], "current")
                    if data_status == "official"
                    else "current"
                ),
            }
            # Let the reviewed observation select its clock. A second school
            # list here could silently drop valid times from both board files.
            if data_status == "official" and (check := schedule_checks.get(item["id"])):
                reader = (
                    _japan_schedule
                    if item["universityId"]
                    in {"the-university-of-tokyo", "nagoya-university"}
                    else scoped_schedule
                )
                record["_reviewedSchedule"] = reader(item, check)
            if data_status == "official" and item["id"] in prerequisites:
                record["prerequisite"] = prerequisites[item["id"]]
            if item["scopeType"] == "programme":
                program = programs.get(item["scopeId"], {}).get("name")
            elif item["scopeType"] == "programme-group":
                program = groups.get(item["scopeId"], {}).get("name")
            else:
                program = "Institution-level default window"
            record["program"] = program or item["scopeId"]
            monitor_id = item.get("basedOnRecordId") or item["id"]
            monitor = source_monitors.get(monitor_id) or {}
            record["sourceMonitor"] = _trim_monitor(
                monitor
                if monitor.get("url", record.get("sourceUrl"))
                == record.get("sourceUrl")
                else None
            )
            if (
                data_status == "official"
                and record["trustStatus"] == "current"
                and (proof := corroborated.get(item["id"]))
            ):
                record["sourceMonitor"]["corroborated"] = True
                record["verifiedAt"] = max(
                    record["verifiedAt"], proof["checkedAt"][:10]
                )
            enriched_records.append(record)
            details = {
                key: record[key]
                for key in (
                    "id",
                    "evidence",
                    "confidenceReason",
                    "basedOnVerifiedAt",
                    "methodology",
                    "dateBasis",
                    "cycleYearBasis",
                )
                if record.get(key) not in (None, "")
            }
            if len(details) > 1:
                detail_records[record["universityId"]].append(details)

    trusted_records = [
        item for item in enriched_records if item["trustStatus"] == "current"
    ]
    status_counts = Counter(
        _application_status(item, today) for item in trusted_records
    )
    qs_ids = {item["id"] for item in universities if item.get("qsPosition") is not None}
    closed_qs_universities = len(
        {
            item["universityId"]
            for item in trusted_records
            if item["universityId"] in qs_ids
            and _application_status(item, today) == "closed"
        }
    )
    initial_records: list[dict] = []
    closed_records: list[dict] = []
    for item in enriched_records:
        bucket = initial_records if _in_initial_bundle(item, today) else closed_records
        bucket.append(item)

    meta = {
        "updatedAt": applications_payload.get("meta", {}).get("updatedAt"),
        "rankingEdition": applications_payload.get("meta", {}).get("rankingEdition"),
        "recordCount": len(universities),
        "qsRecordCount": universities_payload.get("meta", {}).get("qsRecordCount"),
        "officialCount": len(applications_payload.get("applications", [])),
        "trustedOfficialCount": sum(
            trust_statuses.get(item["id"], "current") == "current"
            for item in applications_payload.get("applications", [])
        ),
        "trustStatusCounts": dict(
            Counter(
                trust_statuses.get(item["id"], "current")
                for item in applications_payload.get("applications", [])
            )
        ),
        "predictionCount": len(predictions_payload.get("predictions", [])),
        "recurringCount": len(recurring_payload.get("recurringWindows", [])),
        "statusCounts": dict(status_counts),
        "closedQsUniversityCount": closed_qs_universities,
        "refreshStatus": refresh_payload,
        "monitor": {"meta": monitor_payload.get("meta", {})},
        "adapterHealth": {
            "updatedAt": adapter_health_payload.get("meta", {}).get("updatedAt"),
            "summary": adapter_health_payload.get("meta", {}).get("summary", {}),
        },
    }
    category_labels = {
        item["id"]: {
            "en": item.get("labelEn") or item["id"],
            "zh": item.get("labelZh") or item.get("labelEn") or item["id"],
        }
        for item in categories_payload.get("categories", [])
    }
    # A few last submission dates let the unopened tab count schools without
    # downloading the course directory or evidence on first paint.
    if reviewed_deadlines is not None:
        meta["lastReviewedDeadlineBySchool"] = _last_reviewed_deadlines(
            reviewed_deadlines, programs
        )

    index_payload = {
        "meta": meta,
        "universities": universities,
        "rankings": _trim_rankings(rankings_payload),
        "applicantCategoryLabels": category_labels,
        "records": _compact_records(
            initial_records, university_indexes, share_dates=True
        ),
    }
    if tracker_dir is not None:
        guidance = load_programme_guidance(today=today)
        write_programme_indexes(
            tracker_dir,
            university_indexes,
            visible_programmes(programs, catalogue_reviews(), today),
            guidance,
        )
        if reviewed_deadlines is not None:
            write_compact_json(
                tracker_dir / "reviewed-deadlines.json",
                build_deadline_index(reviewed_deadlines, programs, guidance),
            )
        # The default tracker and calendar share the full active index.
        # Official-only links can defer the recurring and forecast dictionaries.
        official = [r for r in initial_records if r["dataStatus"] == "official"]
        additional = [r for r in initial_records if r["dataStatus"] != "official"]
        write_compact_json(
            tracker_dir / "frontend-board.json",
            {
                **index_payload,
                "records": _compact_records(
                    official, university_indexes, share_dates=True
                ),
            },
        )
        write_compact_json(
            tracker_dir / "frontend-supplement.json",
            {"records": _compact_records(additional, university_indexes)},
        )
    closed_payload = {
        "meta": {
            "recordCount": len(closed_records),
            "generatedFor": today.isoformat(),
        },
        "records": _compact_records(closed_records, university_indexes),
    }
    details_payload = {
        university_id: {"records": records}
        for university_id, records in detail_records.items()
    }
    return index_payload, closed_payload, details_payload


def write_startup_indexes(directory: Path, index: dict, translations: dict) -> None:
    """Keep the public row format stable for the calendar and older clients."""
    records = index["records"]
    dictionaries = records["dictionaries"]
    scopes = dictionaries["scopes"]
    # Like values compress together. Scope and URL references in particular
    # usually repeat or increment, so store their differences from zero.
    columns = [list(values) for values in zip_longest(*records["rows"])]
    if columns:
        for i in (2, 8, 9):
            values = columns[i]
            columns[i] = [values[0], *(b - a for a, b in pairwise(values))]
    packed = {
        **index,
        "records": {
            "version": 6,
            "count": len(records["rows"]),
            "prerequisites": records["prerequisites"],
            "dictionaries": {
                **dictionaries,
                "scopes": [
                    [_search_id(key, name), kind, name] for key, kind, name in scopes
                ],
            },
            "columns": columns,
        },
    }
    write_compact_json(directory / "frontend-start.json", packed)

    # Ship the names and aliases needed by localization.js in the same
    # response as their scope IDs. Other programmes (including past cycles)
    # retain their own keys so later searches never need a second dictionary.
    labels = {}
    for key, value in translations.items():
        if isinstance(value, str):
            labels[key] = value
            continue
        zh = value.get("zh") or value.get("labelZh") or value.get("titleZh")
        aliases = value.get("aliasesZh")
        if zh:
            labels[key] = {"zh": zh, "aliasesZh": aliases} if aliases else zh
    referenced = {key for key, _, _ in scopes}
    packed["labels"] = {
        "scopes": [labels.get(key) for key, _, _ in scopes],
        "other": {key: label for key, label in labels.items() if key not in referenced},
    }
    write_compact_json(directory / "frontend-start-zh.json", packed)


def write_compact_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n",
        encoding="utf-8",
    )
