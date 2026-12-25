from copy import deepcopy
from datetime import date

import pytest

from gradwindow import shared_openings as shared
from gradwindow.io import write_json
from gradwindow.programme_adapters.base import (
    BaseProgrammeAdapter,
    DeadlineObservation,
    DiscoveredCatalog,
    DiscoveredProgramme,
    DiscoveredWindow,
)
from gradwindow.programme_discovery import _candidate_record
from gradwindow.programme_windows import (
    has_official_exact_window,
    known_programme_window_candidates,
)

TODAY = date(2026, 12, 24)
URL = "https://college.example.edu/notice"
PAGE = """<h1>Admissions 2027</h1><time>Published: 2026-11-10</time>
<p>Applications open from the date of publication.</p>
<p>Students enter in Fall 2027.</p>"""


class Adapter(BaseProgrammeAdapter):
    university_id = "college"
    intake = "Fall 2027"
    application_opens_at_basis = "missing"


def records(catalog):
    return [
        (p, _candidate_record(Adapter(), p, None, "today")) for p in catalog.programmes
    ]


@pytest.fixture
def bundle(tmp_path, monkeypatch):
    monkeypatch.setattr(shared, "RULES_PATH", tmp_path / "rules.json")
    monkeypatch.setattr(shared, "UNIVERSITIES_PATH", tmp_path / "schools.json")
    write_json(
        shared.UNIVERSITIES_PATH,
        {"universities": [{"id": "college", "officialDomains": ["example.edu"]}]},
    )
    programmes = [
        DiscoveredProgramme(
            id=pid,
            name=pid,
            degree_type="MS",
            faculty="science",
            department="math",
            source_url="https://example.edu/programmes",
            application_url="https://apply.example.edu/",
            windows=[
                DiscoveredWindow(
                    "Main", "2027-02-28", intake="Fall 2027", opens_at_basis="missing"
                )
            ],
            deadline_text="Closing February 28, 2027",
            parse_status="incomplete",
            evidence_quality="official-full-text",
            evidence_document_hash="hash",
        )
        for pid in ("one", "two")
    ]
    catalog = DiscoveredCatalog(None, programmes)
    rows = []
    for p, c in records(catalog):
        w = c["windows"][0]
        rows.append(
            {
                "draft": {**w, "programmeId": p.id, "universityId": "college"},
                "sourceFingerprint": shared.source_fingerprint(c, w),
                "applicationUrl": p.application_url,
            }
        )
    (group,) = shared.opening_groups(rows)
    rule = {
        "sourceUrl": URL,
        "reviewedBy": "reviewer",
        "reviewedAt": TODAY.isoformat(),
        "basis": "publication",
        "intake": "Fall 2027",
        "scopeText": "Admissions 2027",
        "openingSelector": "p",
        "titleSelector": "h1",
        "dateSelector": "time",
        "dateLine": "Published: 2026-11-10",
        "openingStatement": "Applications open from the date of publication.",
        "intakeStatement": "Students enter in Fall 2027.",
        "opensAt": "2026-11-10",
        "groups": [group["scope"]],
    }
    return catalog, rule


def apply(bundle, html=PAGE):
    catalog, rule = bundle
    write_json(shared.RULES_PATH, {"college": [rule]})
    calls = []

    def fetch(url):
        calls.append(url)
        if not html:
            raise TimeoutError()
        return html

    shared.apply_shared_openings(
        "college", catalog, records(catalog), fetch, today=TODAY
    )
    assert len(calls) == len(set(calls))
    return catalog.diagnostics["sharedOpenings"]


def test_live_notice_matches_the_reviewed_set_in_any_order(bundle):
    catalog, rule = bundle
    catalog.programmes.reverse()
    assert apply(bundle) == {"applied": 2, "reviewRequired": []}
    for p in catalog.programmes:
        assert p.windows[0].opens_at == rule["opensAt"]
        assert p.windows[0].opens_at_basis == "official"
        (candidate,) = known_programme_window_candidates(
            Adapter(), p, {}, None, {}, set(), TODAY.isoformat()
        )
        assert candidate["status"] == "pending"
        assert candidate["openingBasis"] == "official"
        assert URL in candidate["evidenceExcerpt"]
        assert candidate["record"]["sourceUrl"] == p.source_url


@pytest.fixture
def timeline(bundle):
    catalog, rule = bundle
    catalog.programmes.pop()
    programme = catalog.programmes[0]
    programme.evidence_quality = programme.evidence_document_hash = None
    window = programme.windows[0]
    window.intake = "September 2027"
    window.deadline_evidence = DeadlineObservation(
        basis="exact",
        excerpt="September 2027 entry. Main deadline 28 February 2027.",
        date_text="28 February 2027",
        source_url=programme.source_url,
    )
    ((scope, _),) = shared._observations(records(catalog), ["example.edu"])
    rows = [
        ["Applications open", "10 November 2026"],
        ["2027/28 Fall term commences", "1 September 2027"],
    ]
    rule.update(
        basis="timeline",
        titleSelector="h3",
        scopeText="2027/28 Fall Intake",
        dateLine=rows[0][1],
        termDateLine=rows[-1][1],
        termStart="2027-09-01",
        tableHash=shared._digest(rows),
        intake=window.intake,
        groups=[scope],
    )
    title = "<h3>2027/28 Fall Intake</h3>"
    table = (
        "<table><thead><tr><th>Details</th><th>Timeline</th></tr></thead><tbody>"
        + "".join(f"<tr><td>{label}</td><td>{value}</td></tr>" for label, value in rows)
        + "</tbody></table>"
    )
    return bundle, title, table


def test_exact_opening_cannot_upgrade_a_general_calendar_deadline(bundle):
    catalog, _ = bundle
    programme = catalog.programmes[0]
    window = programme.windows[0]
    window.opens_at, window.opens_at_basis = "2026-11-10", "official"
    window.deadline_evidence = DeadlineObservation(
        basis="general-calendar",
        excerpt="Fall 2027. General deadline 28 February 2027",
        date_text="28 February 2027",
        source_url=programme.source_url,
    )
    candidate = _candidate_record(Adapter(), programme, None, TODAY.isoformat())
    assert not has_official_exact_window(candidate["windows"][0])
    assert not known_programme_window_candidates(
        Adapter(), programme, {}, None, {}, set(), TODAY.isoformat()
    )


@pytest.fixture
def rounds(timeline):
    bundle, _, _ = timeline
    catalog, rule = bundle
    window = catalog.programmes[0].windows[0]
    window.intake = "Summer 2027"
    window.deadline_evidence = DeadlineObservation(
        "exact",
        "Summer 2026-2027 28 February 2027",
        "28 February 2027",
        catalog.programmes[0].source_url,
    )
    ((scope, _),) = shared._observations(records(catalog), ["example.edu"])
    rows = [
        [
            "Application Round",
            "Application Opens",
            "Application Deadline",
            "Decision Letters Sent",
        ],
        ["Round 1*", "1 September 2026", "9 November 2026", "January 2027"],
        ["Round 2", "10 November 2026", "28 February 2027", "March 2027"],
    ]
    rule.update(
        basis="round-table",
        intake=window.intake,
        programmeId="one",
        scopeText="The course starts in June 2027. Select Summer 2026-2027.",
        roundLabel="Round 2",
        tableHash=shared._digest(rows),
        groups=[scope],
        closingLine="28 February 2027",
        formUrl="https://college.example.edu/apply",
    )
    page = (
        f'<p>{rule["scopeText"]}</p><a href="/apply">Apply</a><table>'
        + "".join(
            "<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>"
            for row in rows
        )
        + "</table>"
    )
    return bundle, page


def test_round_table_links_a_single_course_to_the_specific_round(rounds):
    bundle, page = rounds
    assert apply(bundle, page)["applied"] == 1
    programme = bundle[0].programmes[0]
    (window,) = programme.windows
    assert window.round == "Round 2"
    assert window.opens_at == "2026-11-10"
    assert "Round 2" in window.opening_evidence
    assert "28 February 2027" in window.closing_evidence
    assert programme.application_url == "https://college.example.edu/apply"


@pytest.mark.parametrize(
    "old,new",
    [
        ("Summer 2026-2027", "Summer 2027-2028"),
        ("Round 2", "Round 1"),
        ("10 November", "11 November"),
        ("28 February", "27 February"),
        ("Application Opens", "Decisions"),
        ("/apply", "/apply-other"),
        ("<table>", "<table><caption>Internal applicants only</caption>"),
    ],
)
def test_round_table_change_fails_closed(rounds, old, new):
    bundle, page = rounds
    check = apply(bundle, page.replace(old, new))
    assert check["applied"] == 0
    assert check["reviewRequired"][0]["affectedScope"]["round"] == "Round 2"
    assert bundle[0].programmes[0].windows[0].opens_at is None


def test_timeline_joins_only_the_reviewed_term_and_course_passage(timeline):
    bundle, title, table = timeline
    catalog, rule = bundle
    other = "<h3>2026/27 Fall Intake</h3>" + table.replace("2026", "2025")
    assert apply(bundle, other + title + table) == {"applied": 1, "reviewRequired": []}
    programme = catalog.programmes[0]
    (candidate,) = known_programme_window_candidates(
        Adapter(), programme, {}, None, {}, set(), TODAY.isoformat()
    )
    assert candidate["status"] == "pending"
    assert candidate["openingBasis"] == "official"
    record = candidate["record"]
    assert record["opensAt"] == rule["opensAt"]
    assert record["sourceUrl"] == programme.source_url
    assert "Main deadline 28 February 2027." in record["evidence"]
    assert "Applications open 10 November 2026" in record["evidence"]
    assert URL in record["evidence"]


@pytest.mark.parametrize(
    "change",
    [
        "duplicate-heading",
        "wrong-cycle",
        "wrong-opening",
        "wrong-term",
        "changed-table",
        "restricted-header",
        "qualification",
        "exception",
        "different-course",
        "missing-proof",
        "unconfirmed-proof",
    ],
)
def test_timeline_cannot_supply_an_opening_after_a_scope_change(timeline, change):
    bundle, title, table = timeline
    catalog, rule = bundle
    programme = catalog.programmes[0]
    window = programme.windows[0]
    if change == "duplicate-heading":
        title += title
    elif change == "wrong-cycle":
        title = title.replace("2027/28", "2028/29")
    elif change == "wrong-opening":
        rule["opensAt"] = "2026-11-09"
    elif change == "wrong-term":
        rule["termStart"] = "2027-09-02"
    elif change == "changed-table":
        table = table.replace("10 November", "11 November")
    elif change == "restricted-header":
        table = table.replace("Details", "Details for part-time applicants")
    elif change == "qualification":
        table = table.replace("<thead>", "<caption>Engineering only</caption><thead>")
    elif change == "exception":
        title += "<p>Except Science MS</p>"
    elif change == "different-course":
        programme.id = "new"
    elif change == "missing-proof":
        programme.evidence_quality = "official-full-text"
        window.deadline_evidence = None
        ((scope, _),) = shared._observations(records(catalog), ["example.edu"])
        rule["groups"] = [scope]
    elif change == "unconfirmed-proof":
        window.deadline_evidence = DeadlineObservation(
            basis="general-calendar",
            excerpt="September 2027 entry. Main deadline 28 February 2027.",
            date_text="28 February 2027",
            source_url=programme.source_url,
        )
    check = apply(bundle, title + table)
    assert not check["applied"] and check["reviewRequired"]
    assert window.opens_at is None


@pytest.mark.parametrize(
    "change",
    [
        "source",
        "guide",
        "applicant",
        "term",
        "new",
        "missing",
        "hash",
        "evidence",
        "duplicate",
        "date",
        "before",
        "portal",
        "inferred",
        "paused",
        "year",
        "authority",
        "reviewer",
        "unreviewed",
    ],
)
def test_no_fallback_to_a_configured_opening_when_any_fact_changes(bundle, change):
    catalog, r = bundle
    p = catalog.programmes[0]
    w = p.windows[0]
    if change == "source":
        w.source_url = "https://example.edu/another"
    if change == "guide":
        r["sourceUrl"] = "https://notexample.edu/"
    if change == "applicant":
        w.applicant_categories = ["domestic"]
    if change == "term":
        w.intake = "Spring 2027"
    if change == "new":
        other = deepcopy(p)
        other.id = "three"
        catalog.programmes.append(other)
    if change == "missing":
        catalog.programmes.pop()
    if change == "hash":
        p.evidence_document_hash = "edited"
    if change == "evidence":
        p.deadline_text += " (doctoral only)"
    if change == "duplicate":
        r["groups"] *= 2
    if change == "date":
        w.closes_at = "2027-01-30"
    if change == "before":
        w.deadline_semantics = "before"
    if change == "portal":
        p.application_url = "https://example.edu/apply"
    if change == "inferred":
        w.opens_at_basis = "inferred"
    if change == "paused":
        p.admission_status = "paused"
    if change == "year":
        r["intake"] = "Summer 2027"
    if change == "authority":
        p.evidence_quality = "search-snippet"
    if change == "reviewer":
        r["reviewedBy"] = " "
    if change == "unreviewed":
        r["opensAt"] = "2026-11-11"
    check = apply(bundle)
    assert not check["applied"] and check["reviewRequired"]
    assert not any(p.windows[0].opens_at for p in catalog.programmes)


@pytest.mark.parametrize(
    "page",
    [
        "",
        PAGE.replace("11-10", "11-11"),
        PAGE.replace("Fall", "Spring"),
        PAGE + PAGE,
        PAGE.replace("Applications", "PhD only. Applications"),
        PAGE.replace("Admissions", "Doctoral Admissions"),
    ],
)
def test_unavailable_or_contradictory_guide_holds_the_group(bundle, page):
    assert apply(bundle, page)["reviewRequired"]


def test_separate_review_scopes_can_share_a_search_but_not_an_approval(bundle):
    catalog, rule = bundle
    catalog.programmes[0].source_url = "https://example.edu/p1"
    scopes = [s for s, _ in shared._observations(records(catalog))]
    assert len(scopes) == 2
    batches = [
        {"scope": s, "programmeIds": [p.id], "changed": 0, "followUps": 0}
        for p, s in zip(catalog.programmes, scopes, strict=True)
    ]
    assert shared.notice_searches(batches)[0]["programmes"] == 2
    batches[1]["followUps"] = 1
    assert shared.notice_searches(batches)[0]["programmes"] == 1
    rule["groups"] = scopes[:1]
    assert apply(bundle)["applied"] == 1
    assert catalog.programmes[1].windows[0].opens_at is None


def test_specific_course_needs_its_own_corroboration_and_exact_semester(bundle):
    catalog, r = bundle
    p = catalog.programmes[0]
    p.windows[0].intake = "Fall admission"
    scope = next(
        s
        for s, _ in shared._observations(records(catalog))
        if s["intake"] == "Fall admission"
    )
    line = "For Fall 2027 admissions, applications open November 10, 2026."
    r.update(
        basis="explicit",
        dateSelector="p",
        scopeText="For Fall 2027 admissions",
        openingStatement=line,
        dateLine=line,
        groups=[scope],
    )
    text = "MS closing February 28, 2027. Admit terms Fall."
    r["programmeEvidence"] = {
        "intake": "Fall 2027",
        "programmeId": "one",
        "programmeText": text,
        "applicationUrl": "https://apply.example.edu/",
        "routeEvidence": "Verified MS route",
    }
    page = f'<p>{line}</p><a href="https://apply.example.edu/">Apply</a><p>{text}</p>'
    assert apply(bundle, page.replace("MS closing", "PhD closing"))["reviewRequired"]
    assert apply(bundle, page.replace("For Fall", "Except MS. For Fall"))[
        "reviewRequired"
    ]
    assert apply(bundle, page)["applied"] == 1
    assert p.windows[0].intake == "Fall 2027"


def test_legacy_categories_match_review_and_publish_the_canonical_id(bundle):
    catalog, rule = bundle
    for p in catalog.programmes:
        w = p.windows[0]
        w.applicant_categories = ["international"]
        w.round = "Overseas applicants"
    ((scope, _),) = shared._observations(records(catalog))
    assert scope["applicantCategories"] == ["international-students"]
    rule["groups"] = [scope]
    assert apply(bundle)["applied"] == 2
    assert all(
        p.windows[0].applicant_categories == ["international-students"]
        for p in catalog.programmes
    )


def test_source_change_provides_new_checklist_without_granting_approval(bundle):
    catalog, rule = bundle
    catalog.programmes[0].evidence_document_hash = "changed"
    result = apply(bundle)
    assert result["applied"] == 0
    (replacement,) = result["observedGroups"]
    assert replacement["programmeIds"] == ["one", "two"]
    assert replacement["scope"]["membershipHash"] != rule["groups"][0]["membershipHash"]
    assert result["reviewRequired"][0]["affectedScope"]["opensAt"] == "2026-11-10"


@pytest.mark.parametrize(
    "change,expected",
    [
        ("none", 2),
        ("previous-date", 0),
        ("wrong-year", 0),
        ("changed-exceptions", 0),
        ("wrong-intake", 0),
        ("wrong-closing", 0),
        ("no-course-review", 1),
        ("edited-course", 1),
        ("wrong-audience", 1),
        ("lost-evidence", 1),
        ("two-notices", 0),
    ],
)
def test_annual_notice_requires_separate_intake_and_individual_course_proof(
    bundle, monkeypatch, change, expected
):
    catalog, rule = bundle
    for p in catalog.programmes:
        p.source_url += "/" + p.id
    scopes = [scope for scope, _ in shared._observations(records(catalog))]
    courses = {
        k: v
        for k, v in scopes[0].items()
        if k not in {"sourceUrl", "count", "membershipHash"}
    }
    courses["sources"] = {s["sourceUrl"]: s["membershipHash"] for s in scopes}
    rule.pop("groups")
    statement = "Applications for 2027 entry will open 10 November 2026."
    line = "Taught courses for 2026 entry opened 1 October 2025. " + statement
    intake = "Apply for Fall 2027. Deadline 28 February 2027."
    exceptions = "Separate route for clinical degrees."
    rule.update(
        basis="entry-year",
        courseGroups=[courses],
        scopeText="Taught courses for 2026 entry opened 1 October 2025. Applications for 2027 entry",
        dateSelector="p",
        dateLine=line,
        openingStatement=statement,
        routeSelector="section",
        routeHash=shared._digest([intake, exceptions]),
        intakeStatement="Apply for Fall 2027.",
    )
    reviews = [
        {
            **s,
            "programmeId": p.id,
            "evidence": [
                {"sourceUrl": s["sourceUrl"], "excerpt": "Closes 28 February 2027."}
            ],
        }
        for p, s in zip(catalog.programmes, scopes, strict=True)
    ]
    monkeypatch.setattr(
        shared, "load_reviewed_deadlines", lambda: {"deadlines": reviews}
    )
    if change == "previous-date":
        rule["opensAt"] = "2025-10-01"
    if change == "wrong-year":
        rule["openingStatement"] = statement.replace("2027", "2028")
    if change == "changed-exceptions":
        exceptions += " Now includes science."
    if change == "wrong-intake":
        rule["intakeStatement"] = "Apply for"
    if change == "wrong-closing":
        intake = intake.replace("28", "27")
        rule["routeHash"] = shared._digest([intake, exceptions])
    if change == "no-course-review":
        reviews.pop()
    if change == "edited-course":
        catalog.programmes[1].source_url += "/new"
    if change == "wrong-audience":
        reviews[1]["applicantCategories"] = ["other"]
    if change == "lost-evidence":
        reviews[1]["evidence"] = []
    html = f"<p>{line}</p><section>{intake}</section><section>{exceptions}</section>"
    if change == "two-notices":
        html += f"<p>{line}</p>"
    check = apply(bundle, html)
    assert check["applied"] == expected
    assert len(check["reviewRequired"]) == 2 - expected
    if expected:
        p = catalog.programmes[0]
        (candidate,) = known_programme_window_candidates(
            Adapter(), p, {}, None, {}, set(), TODAY.isoformat()
        )
        assert candidate["record"]["opensAt"] == "2026-11-10"
        assert "Closes 28 February 2027." in candidate["record"]["evidence"]
        assert statement in candidate["record"]["evidence"]
        assert candidate["status"] == "pending"
