from datetime import date

import pytest

from gradwindow import opening_watches as watches
from gradwindow.io import write_json

TODAY = date(2026, 12, 24)
URL = "https://admit.example.edu/apply"
TEXT = "Apply from early October."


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
