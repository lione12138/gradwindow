"""Join reviewed opening notices to exact, unchanged sets of programme deadlines."""

from __future__ import annotations

import hashlib
import json
import re
from collections import defaultdict
from datetime import date
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup

from .deadline_review import (
    _categories,
    _intake_blocker,
    _mentions_deadline,
    evidence_status,
    source_fingerprint,
)
from .discovery import same_official_domain
from .intakes import parse_intake_details
from .io import read_json
from .paths import OPS_DIR, UNIVERSITIES_PATH
from .reviewed_deadlines import deadline_scope, load_reviewed_deadlines

RULES_PATH = OPS_DIR / "shared-openings.json"


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def _scope(draft, application_url):
    return {
        "universityId": draft["universityId"],
        "intake": draft["intake"],
        "applicantCategories": sorted(draft["applicantCategories"]),
        "round": draft["round"],
        "closesAt": draft["closesAt"],
        "deadlineSemantics": draft.get("deadlineSemantics", "on"),
        "sourceUrl": draft["sourceUrl"],
        "applicationUrl": application_url,
    }


def _seal(scope, members):
    return {
        **scope,
        "count": len(members),
        "membershipHash": _digest([scope, sorted(members)]),
    }


def opening_groups(rows):
    """Keep one checklist per identical source, route and deadline, even after review."""
    buckets = defaultdict(list)
    for row in rows:
        if "sourceFingerprint" not in row or row.get("reviewBlocker"):
            continue
        scope = _scope(row["draft"], row["applicationUrl"])
        buckets[_digest(scope)].append(row)
    groups = []
    for items in buckets.values():
        first = items[0]
        scope = _scope(first["draft"], first["applicationUrl"])
        members = [r["sourceFingerprint"] for r in items]
        group = _seal(scope, members)
        groups.append(
            {
                "scope": group,
                "programmeIds": sorted(r["draft"]["programmeId"] for r in items),
                "reviewedDeadlines": sum("reviewedId" in r for r in items),
                "changed": sum("previousValues" in r for r in items),
                "followUps": sum("followUp" in r for r in items),
            }
        )
    return sorted(
        groups,
        key=lambda g: (
            not g["changed"],
            -g["scope"]["count"],
            g["scope"]["closesAt"],
            g["scope"]["membershipHash"],
        ),
    )


def notice_searches(groups):
    """Prioritise looking up a common notice. These are never approval scopes."""
    buckets = defaultdict(list)
    for group in groups:
        scope = group["scope"]
        if group["changed"] or group["followUps"]:
            continue
        key = (
            scope["universityId"],
            scope["intake"],
            tuple(scope["applicantCategories"]),
        )
        buckets[key].append(group)
    results = []
    for (uid, intake, categories), items in buckets.items():
        results.append(
            {
                "universityId": uid,
                "intake": intake,
                "applicantCategories": list(categories),
                "programmes": len({pid for g in items for pid in g["programmeIds"]}),
                "observations": sum(g["scope"]["count"] for g in items),
                "firstDeadline": min(g["scope"]["closesAt"] for g in items),
                "groups": [g["scope"]["membershipHash"] for g in items],
            }
        )
    return sorted(
        results, key=lambda s: (-s["programmes"], s["firstDeadline"], s["universityId"])
    )


def _official(url, domains):
    parsed = urlsplit(url or "")
    return (
        parsed.scheme == "https"
        and not parsed.username
        and same_official_domain(url, domains)
    )


def _normalise(text):
    return " ".join(text.split())


def _timeline(rule, soup):
    """Read an opening only inside the reviewed intake's table."""
    titles = [
        h
        for h in soup.select(rule["titleSelector"])
        if _normalise(h.get_text(" ", strip=True)) == rule["scopeText"]
    ]
    if len(titles) != 1:
        raise ValueError("Missing or ambiguous intake heading")
    table = titles[0].find_next_sibling()
    if not table or table.name != "table":
        raise ValueError("Missing intake timetable")
    headers = [
        _normalise(th.get_text(" ", strip=True)) for th in table.select("thead th")
    ]
    if (
        headers != ["Details", "Timeline"]
        or table.select_one("caption, tfoot, tbody th, thead td, table")
        or len(table.select("thead tr")) != 1
        or len(table.select("tbody")) != 1
        or len(table.select("tr")) != len(table.select("tbody tr")) + 1
    ):
        raise ValueError("Timetable scope or layout changed")
    rows = [
        [
            _normalise(cell.get_text(" ", strip=True))
            for cell in row.find_all("td", recursive=False)
        ]
        for row in table.select("tbody tr")
    ]
    opening = date.fromisoformat(rule["opensAt"])
    start = date.fromisoformat(rule["termStart"])
    year = start.year
    if (
        _digest(rows) != rule["tableHash"]
        or rule["intake"] != start.strftime("%B %Y")
        or rule["scopeText"] != f"{year}/{str(year + 1)[-2:]} Fall Intake"
        or not rows
        or rows[0] != ["Applications open", rule["dateLine"]]
        or rows[-1]
        != [f"{year}/{str(year + 1)[-2:]} Fall term commences", rule["termDateLine"]]
        or not _mentions_deadline(rows[-1][1], start)
        or not _mentions_deadline(rows[0][1], opening)
        or sum(bool(row) and row[0].casefold() == "applications open" for row in rows)
        != 1
    ):
        raise ValueError("Opening timetable, entry term or date changed")
    return opening


def _round_table(rule, scope, programme, window, html, domains):
    """Match the portal's term and final day to one named row on the course page."""
    soup = BeautifulSoup(html, "html.parser")
    proof = window.deadline_evidence
    tables = soup.find_all("table")
    if (
        scope["count"] != 1
        or rule["programmeId"] != programme.id
        or len(programme.windows) != 1
        or not proof
        or proof.basis != "exact"
        or scope["deadlineSemantics"] != "on"
        or len(tables) != 1
        or tables[0].find("caption")
        or not _official(rule["formUrl"], domains)
        or rule["formUrl"]
        not in {urljoin(rule["sourceUrl"], a["href"]) for a in soup.select("a[href]")}
    ):
        raise ValueError("Programme, application form or round table changed")
    term = re.search(
        r"\b(?:Autumn|Winter|Spring|Summer) 20\d\d-20\d\d\b", proof.excerpt
    )
    if (
        not term
        or term.group() not in rule["scopeText"]
        or _normalise(soup.get_text(" ", strip=True)).count(rule["scopeText"]) != 1
    ):
        raise ValueError("Entry term must match the course and catalogue")
    rows = [
        [
            _normalise(cell.get_text(" ", strip=True))
            for cell in tr.find_all(["td", "th"], recursive=False)
        ]
        for tr in tables[0].select("tr")
    ]
    selected = [row for row in rows if row and row[0] == rule["roundLabel"]]
    opening = date.fromisoformat(rule["opensAt"])
    if (
        not rows
        or _digest(rows) != rule["tableHash"]
        or rows[0][:3]
        != ["Application Round", "Application Opens", "Application Deadline"]
        or len(selected) != 1
        or not re.fullmatch(r"Round [1-9]\d*", rule["roundLabel"])
        or selected[0][1:3] != [rule["dateLine"], rule["closingLine"]]
        or not _mentions_deadline(rule["dateLine"], opening)
        or not _mentions_deadline(
            rule["closingLine"], date.fromisoformat(scope["closesAt"])
        )
    ):
        raise ValueError("Round, opening or closing row changed")
    return opening


def _read_notice(rule, html):
    """Require both the exact date line and the reviewed statement of its meaning."""
    soup = BeautifulSoup(html, "html.parser")
    if rule["basis"] == "timeline":
        return _timeline(rule, soup)
    lines = soup.select(rule["dateSelector"])
    if rule["basis"] == "explicit":
        lines = [
            line
            for line in lines
            if rule["scopeText"] in _normalise(line.get_text(" ", strip=True))
        ]
    if (
        len(lines) != 1
        or _normalise(lines[0].get_text("", strip=True)) != rule["dateLine"]
    ):
        raise ValueError("Opening date line changed or ambiguous")
    statement = rule["openingStatement"]
    if rule["scopeText"] not in _normalise(soup.get_text("", strip=True)):
        raise ValueError("Opening scope or wording changed")
    opening = date.fromisoformat(rule["opensAt"])
    if not _mentions_deadline(rule["dateLine"], opening):
        raise ValueError("The opening must appear verbatim on the official notice")
    if rule["basis"] == "entry-year":
        # Adjacent sentences can give different dates for successive cohorts.
        # The year must qualify this exact opening, even if the other day
        # also occurs verbatim in the reviewed paragraph.
        year = parse_intake_details(rule["intake"])["cycleYear"]
        if (
            not re.fullmatch(
                rf"Applications for {year} entry (?:will )?open (?:on )?"
                r"\d{1,2} [A-Za-z]+ 20\d\d\.",
                statement,
            )
            or not _mentions_deadline(statement, opening)
            or re.split(r"(?<=\.) +", rule["dateLine"]).count(statement) != 1
            or rule["scopeText"] not in rule["dateLine"]
        ):
            raise ValueError("Entry year and opening day must match one sentence")
    elif rule["basis"] == "publication":
        titles = soup.select(rule["titleSelector"])
        paragraphs = [
            _normalise(p.get_text("", strip=True))
            for p in soup.select(rule["openingSelector"])
        ]
        if (
            len(titles) != 1
            or _normalise(titles[0].get_text("", strip=True)) != rule["scopeText"]
            or paragraphs.count(statement) != 1
            or paragraphs.count(rule["intakeStatement"]) != 1
        ):
            raise ValueError("Publication, intake or opening paragraph changed")
        if not re.search(
            r"即日起|自发布之日起|from the date of publication", statement, re.I
        ):
            raise ValueError("The publication date alone is not an opening date")
    elif (
        rule["basis"] != "explicit"
        or rule["dateLine"] != statement
        or not re.search(r"\bopen(?:s|ing)?\b|开放申请|开始申请", statement, re.I)
    ):
        raise ValueError("Missing explicit opening statement")
    return opening


def _rule_scopes(rule):
    # Separate course pages may share a submission route. Keep a distinct
    # fingerprint for each page so one course edit cannot affect its peers.
    yield from rule.get("groups", [])
    for batch in rule.get("courseGroups", []):
        scope = {k: v for k, v in batch.items() if k != "sources"}
        for url, key in batch["sources"].items():
            yield {**scope, "sourceUrl": url, "membershipHash": key, "count": 1}


def _read_route(rule, html):
    soup = BeautifulSoup(html, "html.parser")
    sections = [
        _normalise(section.get_text(" ", strip=True))
        for section in soup.select(rule["routeSelector"])
    ]
    # Include the list of exceptions alongside the dated entry section.
    intake = [s for s in sections if rule["intakeStatement"] in s]
    if (
        len(intake) != 1
        or rule["intake"] not in rule["intakeStatement"]
        or _digest(sections) != rule["routeHash"]
    ):
        raise ValueError("Intake, deadlines or application exceptions changed")
    return intake[0]


def _reviewed_closing(scope, programme, intake_text, deadlines):
    record = deadlines.get((scope["universityId"], programme.id, deadline_scope(scope)))
    day = date.fromisoformat(scope["closesAt"])
    if (
        scope["count"] != 1
        or not record
        or _scope(record, scope["applicationUrl"])
        != _scope(scope, scope["applicationUrl"])
        or not _mentions_deadline(intake_text, day)
    ):
        raise ValueError("Individual deadline and confirmed entry route must agree")
    for item in record["evidence"]:
        if item["sourceUrl"] == scope["sourceUrl"] and _mentions_deadline(
            item["excerpt"], day
        ):
            return f"{scope['intake']}. {item['excerpt']} ({scope['sourceUrl']})"
    raise ValueError("Missing reviewed course deadline evidence")


def _validate_scope(rule, scope, domains, today):
    if not all(
        _official(url, domains)
        for url in (rule["sourceUrl"], scope["sourceUrl"], scope["applicationUrl"])
    ):
        raise ValueError("Expected official notice, deadline and application URLs")
    intake = scope["intake"]
    if proof := rule.get("programmeEvidence"):
        # A seasonal label alone never supplies its year. It can only be
        # joined to an explicitly dated notice and a single reviewed course.
        if (
            scope["count"] != 1
            or rule["basis"] != "explicit"
            or not re.fullmatch(r"(Fall|Autumn|Spring|Summer|Winter) admission", intake)
            or not re.fullmatch(rf"{intake.split()[0]} 20\d{{2}}", proof["intake"])
            or proof["intake"] not in rule["openingStatement"]
            or not _official(proof["applicationUrl"], domains)
            or not _mentions_deadline(
                proof["programmeText"], date.fromisoformat(scope["closesAt"])
            )
        ):
            raise ValueError("Unconfirmed programme cycle")
        intake = proof["intake"]
    if (
        not rule["reviewedBy"].strip()
        or date.fromisoformat(rule["reviewedAt"]) > today
        or not rule["scopeText"].strip()
        or (
            rule["basis"] not in {"timeline", "round-table"}
            and not rule["openingStatement"].strip()
        )
        or str(parse_intake_details(intake)["cycleYear"]) not in rule["scopeText"]
        or intake != rule["intake"]
        or (rule["basis"] == "explicit" and intake not in rule["openingStatement"])
        or _intake_blocker({**scope, "intake": intake})
    ):
        raise ValueError("Missing review or wrong intake year")
    opening = date.fromisoformat(rule["opensAt"])
    deadline = date.fromisoformat(scope["closesAt"])
    if opening > deadline or (
        opening == deadline and scope["deadlineSemantics"] == "before"
    ):
        raise ValueError("No valid application period")


def _check_programme(proof, scope, programme, html, notice):
    text = proof["programmeText"]
    source = scope["sourceUrl"]
    soup = BeautifulSoup(html, "html.parser")
    form = proof["applicationUrl"]
    if (
        len(programme.windows) != 1
        or programme.id != proof["programmeId"]
        or proof["intake"].split()[0] not in text
        or _normalise(soup.get_text(" ", strip=True)).count(text) != 1
        or scope["applicationUrl"]
        not in {urljoin(source, a["href"]) for a in soup.select("a[href]")}
        or form
        not in {
            a["href"].split("?")[0]
            for a in BeautifulSoup(notice, "html.parser").select("a[href]")
        }
    ):
        raise ValueError("Programme, term, deadline or application route changed")


def _observations(candidates, domains=()):
    buckets = defaultdict(list)
    for programme, candidate in candidates:
        if programme.admission_status == "paused":
            continue
        for window, raw in zip(programme.windows, candidate["windows"], strict=True):
            if (
                window.opens_at
                or evidence_status(candidate, raw, domains) != "official-full-text"
                or window.opens_at_basis not in (None, "missing")
                or raw["opensAtBasis"] != "missing"
                or raw.get("scopeType")
                or not raw["applicantCategories"]
                or not raw["round"]
                or raw.get("deadlineSemantics", "on") not in {"on", "before"}
            ):
                continue
            scope = _scope(
                {**_categories(raw), "universityId": candidate["universityId"]},
                candidate["programme"]["applicationUrl"],
            )
            buckets[_digest(scope)].append(
                (scope, source_fingerprint(candidate, raw), programme, window)
            )
    for members in buckets.values():
        yield _seal(members[0][0], [m[1] for m in members]), members


def apply_shared_openings(university_id, catalog, candidates, fetcher, *, today):
    """Enrich discoveries only. A new cohort, exception or edited source needs review."""
    rules = read_json(RULES_PATH, {}).get(university_id, [])
    if not rules or catalog.application_opens_at:
        return
    domains = next(
        u["officialDomains"]
        for u in read_json(UNIVERSITIES_PATH)["universities"]
        if u["id"] == university_id
    )
    groups = {
        scope["membershipHash"]: (scope, members)
        for scope, members in _observations(candidates, domains)
    }
    claims = defaultdict(list)
    deadlines = {}
    if any(rule["basis"] == "entry-year" for rule in rules):
        deadlines = {
            (d["universityId"], d["programmeId"], deadline_scope(d)): d
            for d in load_reviewed_deadlines()["deadlines"]
            if d["universityId"] == university_id
        }
    for rule in rules:
        for scope in _rule_scopes(rule):
            if scope["closesAt"] >= today.isoformat():
                claims[scope["membershipHash"]].append((rule, scope))
    pages = {}

    def page(url):
        if url not in pages:
            try:
                pages[url] = fetcher(url)
            except Exception:
                pages[url] = ""
        return pages[url]

    notices = {}

    def checked(reader, rule, url):
        key = (reader, id(rule), url)
        if key not in notices:
            try:
                notices[key] = reader(rule, page(url)), None
            except ValueError as exc:
                notices[key] = None, str(exc)
        value, error = notices[key]
        if error is not None:
            raise ValueError(error)
        return value

    applied = 0
    failures = []
    for key, entries in claims.items():
        rule, scope = entries[0]
        url = rule["sourceUrl"]
        try:
            if len(entries) != 1 or key not in groups or groups[key][0] != scope:
                raise ValueError("Programme set, source evidence or route changed")
            _validate_scope(rule, scope, domains, today)
            closing = None
            if rule["basis"] == "round-table":
                _, _, p, w = groups[key][1][0]
                opening = _round_table(rule, scope, p, w, page(url), domains)
                closing = f"{w.deadline_evidence.excerpt} ({scope['sourceUrl']})"
            else:
                opening = checked(_read_notice, rule, url)
            if rule["basis"] == "timeline":
                _, _, p, w = groups[key][1][0]
                proof_text = w.deadline_evidence
                if (
                    scope["count"] != 1
                    or not proof_text
                    or proof_text.basis != "exact"
                    or scope["intake"] != w.intake
                    or scope["sourceUrl"] != p.source_url
                    or scope["closesAt"] >= rule["termStart"]
                ):
                    raise ValueError("Missing matching course and entry evidence")
                closing = f"{proof_text.excerpt} ({scope['sourceUrl']})"
            if rule["basis"] == "entry-year":
                route = scope["applicationUrl"]
                closing = _reviewed_closing(
                    scope,
                    groups[key][1][0][2],
                    checked(_read_route, rule, route),
                    deadlines,
                )
            if proof := rule.get("programmeEvidence"):
                _check_programme(
                    proof,
                    scope,
                    groups[key][1][0][2],
                    page(scope["sourceUrl"]),
                    page(url),
                )
        except ValueError as exc:
            failures.append(
                {
                    "sourceUrl": url,
                    "membershipHash": key,
                    "reason": str(exc),
                    "affectedScope": {
                        "sourceUrl": scope["sourceUrl"],
                        "round": rule.get("roundLabel", scope["round"]),
                        "intake": rule["intake"],
                        "opensAt": rule["opensAt"],
                        "closesAt": scope["closesAt"],
                        "applicantCategories": scope["applicantCategories"],
                    },
                }
            )
            continue
        for _, _, programme, window in groups[key][1]:
            if proof:
                window.intake = proof["intake"]
                programme.application_url = proof["applicationUrl"]
                programme.deadline_text = (
                    f"{proof['programmeText']} ({scope['sourceUrl']}). "
                    f"{proof['routeEvidence']} ({scope['applicationUrl']})"
                )
            window.opens_at = opening.isoformat()
            window.applicant_categories = list(scope["applicantCategories"])
            window.opens_at_basis = "official"
            if closing:
                window.closing_evidence = closing
            if rule["basis"] == "round-table":
                window.round = rule["roundLabel"]
                programme.application_url = rule["formUrl"]
                window.opening_evidence = (
                    f"{rule['scopeText']} {window.round}. Application opens {rule['dateLine']}. "
                    f"Application deadline {rule['closingLine']}. ({url})"
                )
            elif rule["basis"] == "timeline":
                window.opening_evidence = (
                    f"{rule['scopeText']}. Applications open {rule['dateLine']}. "
                    f"Term commences {rule['termDateLine']}. ({url})"
                )
            else:
                window.opening_evidence = (
                    f"{rule['dateLine']} {rule['openingStatement']} ({url})"
                    if rule["basis"] == "publication"
                    else f"{rule['dateLine']} ({url})"
                )
            if all(
                w.opens_at and w.opens_at_basis == "official" for w in programme.windows
            ):
                programme.parse_status = "parsed"
            applied += 1
    if claims:
        catalog.diagnostics["sharedOpenings"] = {
            "applied": applied,
            "reviewRequired": failures,
        }
    if failures:
        # Already-published routes are absent from the ordinary review queue.
        # Keep replacement checklists available without accepting their facts.
        catalog.diagnostics["sharedOpenings"]["observedGroups"] = [
            {"scope": scope, "programmeIds": sorted(p.id for _, _, p, _ in members)}
            for scope, members in groups.values()
            if scope["closesAt"] >= today.isoformat()
        ]
        catalog.warnings.append(
            {
                "sourceUrl": failures[0]["sourceUrl"],
                "reason": f"{len(failures)} shared opening group(s) need review.",
            }
        )
