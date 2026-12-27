from datetime import date

import pytest

from gradwindow import opening_watches as watches
from gradwindow.io import write_json
from gradwindow.window_reviews import observation_fingerprint

TODAY = date(2026, 12, 24)
URL = "https://admit.example.edu/apply"
TEXT = "Apply from early October."


def test_passages_compare_each_official_source_once_without_renewing_guidance(watch):
    policy = {
        "universityId": "one",
        "programmeIds": ["course"],
        "intake": "October 2027",
        "verifiedAt": "2026-12-20",
        "reviewThrough": "2026-12-25",
        "watchExcerpts": True,
        "sourceUrl": URL,
        "excerpt": TEXT,
        "portalUrl": URL + "/portal",
        "portalExcerpt": "A different deadline",
    }
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("portal"):
            raise OSError("offline")
        return "<p>Apply from <strong>early</strong> October.</p>"

    def statuses(policies, deadlines=(), day=TODAY):
        checks = watches.check_reviewed_passages(policies, deadlines, day, fetch)
        return [x["status"] for x in checks]

    assert statuses([policy, {**policy, "sourceUrl": "https://outside.test/"}]) == [
        "matched",
        "unavailable",
        "untrusted",
        "unavailable",
    ]
    assert calls == [URL, URL + "/portal"]
    assert statuses([{**policy, "watchExcerpts": False}]) == []
    assert statuses([policy], day=date(2026, 12, 30)) == []
    early = {
        "id": "one",
        "programmeId": "course",
        "universityId": "one",
        "intake": "October 2027",
        "sourceUrl": URL,
        "closesAt": "2026-12-29",
        "evidence": [{"sourceUrl": URL, "excerpt": TEXT}],
    }
    later = {
        **early,
        "id": "two",
        "closesAt": "2027-01-15",
        "restriction": {"sourceUrl": URL, "excerpt": "Permission required"},
    }
    assert statuses(
        [{**policy, "deadlineId": "one"}],
        [
            early,
            later,
            {**later, "programmeId": "other"},
            {**later, "intake": "October 2028"},
        ],
        day=date(2026, 12, 30),
    ) == ["matched", "changed"]
    assert calls == [URL, URL + "/portal", URL]
    assert policy["reviewThrough"] == "2026-12-25"


def test_supplementary_schedule_checks_are_bound_ordered_and_read_only(watch):
    main = URL + "/main"
    row = {
        "id": "one-application",
        "scopeType": "programme",
        "scopeId": "course",
        "universityId": "one",
        "sourceUrl": main,
        "closesAt": "2027-01-08",
    }
    quote = {
        "sourceUrl": URL,
        "excerpt": "Fall 2027 … Opens today … Closes Friday",
        "watchExcerpt": True,
    }
    stamp = "2026-12-22T00:00:00Z"
    proof = {
        "method": "reviewed-schedule",
        "checkedAt": stamp,
        "reviewedBy": "reviewer",
        "programmeId": "course",
        "universityId": "one",
        "sourceUrl": main,
        "observations": {row["id"]: observation_fingerprint(row)},
        "evidence": [
            quote,
            {**quote, "sourceUrl": main},
            {**quote, "watchExcerpt": False},
            {**quote, "excerpt": "Fall 2027 … Closes Friday … Opens today"},
            {**quote, "sourceUrl": "https://outside.test/"},
            {**quote, "sourceUrl": URL + "/empty"},
        ],
    }
    calls = []

    def fetch(url):
        calls.append(url)
        if url.endswith("/empty"):
            return '<script src="/_Incapsula_Resource"></script>Request unsuccessful'
        return (
            "<div>Fall 2027</div> Opens <em>today</em>. Closes Friday"
            if url == URL
            else ""
        )

    checks = watches.check_reviewed_passages(
        [],
        [],
        TODAY,
        fetch,
        schedules=[
            (row, proof),
            ({**row, "closesAt": "2027-01-09"}, proof),
            (row, {**proof, "checkedAt": "2026-12-25T00:00:00Z"}),
            (row, {**proof, "method": "official-course-panel"}),
        ],
    )
    assert [item["status"] for item in checks] == [
        "matched",
        "changed",
        "untrusted",
        "unavailable",
    ]
    assert all(
        item["field"] == "schedule" and item["applicationId"] == row["id"]
        for item in checks
    )
    assert calls == [URL, URL + "/empty"]
    assert proof["checkedAt"] == stamp
    assert not watches._matches_passage(
        "Fall 2027 Opens today Closes Friday", quote["excerpt"]
    )


@pytest.fixture
def watch(monkeypatch, tmp_path):
    monkeypatch.setattr(watches, "UNIVERSITIES_PATH", tmp_path / "directory.json")
    monkeypatch.setattr(watches, "WATCHES_PATH", tmp_path / "rules.json")
    write_json(
        watches.UNIVERSITIES_PATH,
        {"universities": [{"id": "one", "officialDomains": ["example.edu"]}]},
    )
    scope = {
        "universityId": "one",
        "intake": "September 2027",
        "count": 1,
        "deadlineSemantics": "on",
        "closesAt": "2027-01-01",
    }
    groups = [
        {
            "scope": {**scope, "membershipHash": key},
            "reviewedDeadlines": int(key != "pending"),
            "changed": int(key == "changed"),
            "followUps": int(key == "held"),
        }
        for key in ("one", "two", "pending", "changed", "held")
    ]
    groups[1]["scope"]["deadlineSemantics"] = "before"
    rule = {
        "universityId": "one",
        "intake": "September 2027",
        "groupsHash": watches._digest(["one", "two"]),
        "reviewedBy": "reviewer",
        "reviewedAt": "2026-12-24",
        "recheckOn": "2026-12-31",
        "pages": [
            {"url": URL, "selector": "main p", "textHash": watches._digest(TEXT)},
            {"url": URL, "selector": "main h2", "textHash": watches._digest("Courses")},
        ],
    }
    return groups, rule


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ("unchanged", None),
        ("date", "changed"),
        ("new-page", "unavailable"),
        ("ambiguous", "unavailable"),
        ("timeout", "unavailable"),
        ("other-school", "untrusted"),
        ("edited-course", "scope-changed"),
        ("no-review", "missing-review"),
        ("today", "review-due"),
        ("indefinite", "review-due"),
    ],
)
def test_only_defer_confirmed_stable_nonurgent_guidance(watch, change, reason):
    groups, rule = watch
    calls = []

    def fetch(url):
        calls.append(url)
        if change == "timeout":
            raise TimeoutError()
        if change == "new-page":
            return "<p>Not found</p>"
        text = "Applications open 1 October 2026." if change == "date" else TEXT
        para = f"<p>  {text}  </p>"
        return (
            "<header>New site menu</header><main><h2>Courses</h2>"
            + para * (2 if change == "ambiguous" else 1)
            + "</main>"
        )

    if change == "edited-course":
        groups[0]["scope"]["membershipHash"] = "edited"
    if change == "other-school":
        for page in rule["pages"]:
            page["url"] = "https://notexample.edu/apply"
    if change == "no-review":
        rule["reviewedBy"] = " "
    if change == "today":
        rule["recheckOn"] = TODAY.isoformat()
    if change == "indefinite":
        rule["recheckOn"] = "2028-01-01"
    write_json(watches.WATCHES_PATH, [rule])
    (report,), waiting = watches.check_watches(groups, TODAY, fetch)
    assert calls == ([] if change == "other-school" else [URL])
    if reason:
        assert reason in report["reasons"]
        assert not waiting
    else:
        assert report["reasons"] == []
        # A submission required before Jan 1 is due in exactly seven days.
        assert waiting == ["one"]


def test_changed_scope_identifies_only_new_or_edited_groups_without_deferring(watch):
    groups, rule = watch
    groups[0]["scope"]["membershipHash"] = "edited"
    groups[0]["programmeIds"] = ["course"]
    rule["reviewedMembershipHashes"] = ["one", "two"]
    write_json(watches.WATCHES_PATH, [rule])

    def fetch(url):
        return f"<main><h2>Courses</h2><p>{TEXT}</p></main>"

    (report,), waiting = watches.check_watches(groups, TODAY, fetch)
    assert not waiting
    assert report["reasons"] == ["scope-changed"]
    assert report["scopeChanges"] == {
        "newOrChanged": ["edited"],
        "noLongerMatched": ["one"],
        "programmeIds": ["course"],
    }
    # The diagnostic list cannot override the signed-off group set.
    rule["reviewedMembershipHashes"] = ["edited", "two"]
    write_json(watches.WATCHES_PATH, [rule])
    (report,), waiting = watches.check_watches(groups, TODAY, fetch)
    assert not waiting
    assert report["reasons"] == ["scope-changed"]
    assert "scopeChanges" not in report
    rule["reviewedMembershipHashes"] = ["one", "two"]
    write_json(watches.WATCHES_PATH, [rule])
    (report,), waiting = watches.check_watches(groups[1:], TODAY, fetch)
    assert not waiting
    assert report["scopeChanges"]["newOrChanged"] == []
    assert report["scopeChanges"]["noLongerMatched"] == ["one"]
