import json
from copy import deepcopy
from datetime import date, timedelta

import pytest
from bs4 import BeautifulSoup

from gradwindow.course_policy import CourseRule, course_rules, policy_key, policy_scope
from gradwindow.deadline_review import bind_deadline_evidence
from gradwindow.programme_adapters.base import DeadlineObservation
from gradwindow.programme_adapters.sydney import _course_policy
from gradwindow.programme_adapters.uq import _policy_instructions

DAY = date(2026, 12, 25)
URL = "https://example.edu/courses/test.html"
PID = "test-course"


def sample(basis="relative-year"):
    course = {"id": PID, "universityId": "one", "sourceUrl": URL}
    window = {
        "intake": "Semester 2 2027",
        "round": "Semester 2",
        "applicantCategories": ["international-students"],
        "opensAt": None,
        "opensAtBasis": "missing",
        "closesAt": "2027-05-31",
        "sourceUrl": URL,
    }
    key = policy_scope(window)
    candidate = {
        "type": "known-programme-window-guidance",
        "universityId": "one",
        "status": "pending",
        "programme": course,
        "policyContext": {"offered": [key], "standard": [2], "instructions": "initial"},
        "windows": [window],
    }
    text = "Semester 2 closes on 31 May of the year of entry."
    bind_deadline_evidence(
        candidate, window, DeadlineObservation(basis, text, "31 May", URL)
    )
    rule = CourseRule(
        universityId="one",
        programmeId=PID,
        sourceUrl=URL,
        basis=basis,
        fingerprint=policy_key(candidate),
        decisions={key: "guidance"},
        excerpt=text,
        text="Semester 2, by 31 May of the year of entry.",
        textZh="第二学期通常于入学当年 5 月 31 日截止。",
        verifiedAt=DAY,
        reviewThrough=DAY + timedelta(days=7),
        reviewedBy="test",
    )
    return candidate, rule


def evaluate(c, r, day=DAY):
    return course_rules(
        [r],
        {"one": {"officialDomains": ["example.edu"]}},
        {PID: c["programme"]},
        day,
        candidates=[c],
    )


@pytest.mark.parametrize("basis", ["general-calendar", "relative-year"])
def test_verified_policy_never_supplies_a_date_or_open_status(basis):
    c, r = sample(basis)
    c["detectedAt"] = "a later scan"
    guidance, checks = evaluate(c, r)
    assert checks[PID]["status"] == "current"
    assert set(guidance[PID]) == {
        "kind",
        "text",
        "textZh",
        "sourceUrl",
        "verifiedAt",
        "reviewThrough",
    }
    assert not evaluate(c, r, DAY + timedelta(days=8))[0]
    c["evidenceStale"] = True
    assert not evaluate(c, r)[0]


@pytest.mark.parametrize(
    "change",
    [
        "category",
        "text",
        "instructions",
        "added",
        "missing",
        "different-course",
        "different-year",
    ],
)
def test_semester_or_qualification_change_requires_another_review(change):
    c, r = sample()
    w = c["windows"][0]
    if change == "category":
        w["applicantCategories"] = ["domestic-students"]
    elif change == "text":
        w["deadlineEvidence"]["excerpt"] += " Exceptions apply."
    elif change == "instructions":
        c["policyContext"]["instructions"] = "new course exception"
    elif change == "added":
        c["windows"].append(deepcopy(w))
    elif change == "missing":
        c["windows"] = []
    elif change == "different-year":
        w["intake"] = "Semester 2 2028"
    else:
        c["programme"]["sourceUrl"] = "https://example.edu/other"
    public, checks = evaluate(c, r)
    assert public == {}
    assert checks[PID]["status"] != "current"


def test_course_switches_and_primary_quote_must_agree_even_if_digest_matches():
    for basis in ["general-calendar", "relative-year"]:
        c, r = sample(basis)
        if basis == "general-calendar":
            c["policyContext"]["standard"] = [1]
        else:
            r.excerpt = "A different rule from a neighbouring tab"
        r.fingerprint = policy_key(c)
        assert evaluate(c, r)[0] == {}
        c, r = sample(basis)
        c["policyContext"]["offered"] = []
        r.fingerprint = policy_key(c)
        assert evaluate(c, r)[0] == {}
        r.decisions = {policy_scope(c["windows"][0]): "not-offered"}
        r.text = None
        r.text_zh = None
        public, checks = evaluate(c, r)
        assert not public and checks[PID]["status"] == "current"


def test_no_unapproved_policy_fields_duplicate_or_off_domain_rules():
    c, r = sample()
    with pytest.raises(ValueError):
        CourseRule.model_validate({**r.model_dump(), "closesAt": "2027-05-31"})
    with pytest.raises(ValueError):
        course_rules(
            [r, r],
            {"one": {"officialDomains": ["example.edu"]}},
            {PID: c["programme"]},
            DAY,
            candidates=[c],
        )
    with pytest.raises(ValueError):
        evaluate(
            c,
            CourseRule.model_validate(
                {**r.model_dump(), "source_url": "https://example.org/other"}
            ),
        )


def test_sydney_course_join_excludes_absent_terms_and_pins_csp_exceptions():
    rule = {
        "showStandardS1ClosingDate": True,
        "showStandardS2ClosingDate": False,
        "cspDOM1ClosingDate": "earlier cutoff",
    }
    model = {
        "link": URL,
        "isPG": True,
        "isPC": True,
        "coursecitizenship": "DOM|INT",
        "availableYears": "2026|2027",
        "ippCode": "abc",
        ":items": {
            "nd-key-information-panel": {
                "domSem1": True,
                "intSem1": False,
                "intSem2": True,
            },
            "nd-submit-how-to-apply": rule,
        },
    }
    attr = {
        "active": True,
        "published": True,
        "status": "P",
        "supportedYears": [2027],
        "offeredYears": ["2027"],
        "feeSummary": {
            "feesByYear": [
                {"year": 2027, "fees": [{"type": "DOMCSP"}, {"type": "INTFEE"}]}
            ]
        },
    }
    core = {"attributes": attr, "id": "abc"}

    def check():
        return _course_policy(
            URL, lambda u: json.dumps(model if u.endswith(".model.json") else core)
        )

    initial = check()
    assert initial["standard"] == [1]
    assert initial["offered"] == [
        "Semester 1 2027 | domestic-students",
        "Semester 2 2027 | international-students",
    ]
    core["aemCachedAt"] = "later"
    assert check() == initial
    model[":items"]["nd-cricos-message"] = {
        "messageTitle": "Student visas for semester one only"
    }
    assert check() != initial
    del model[":items"]["nd-cricos-message"]
    rule["cspDOM1ClosingDate"] = "changed"
    assert check() != initial
    core["id"] = "other"
    assert check() is None
    core["id"] = "abc"
    attr["offeredYears"] = ["2026"]
    assert check() is None


def test_uq_visa_conditions_are_pinned_but_changing_stories_are_ignored():
    def signature(text, story):
        return _policy_instructions(
            BeautifulSoup(
                f'<section data-student-type="international"><h3>Student visas</h3>{text}</section><section data-student-type="international"><h3>Stories</h3>{story}</section>',
                "html.parser",
            )
        )

    assert signature("Full time", "a") == signature("Full time", "b")
    assert signature("Full time", "a") != signature("No student visa", "a")


def test_public_catalogue_rules_cover_only_reviewed_courses():
    from gradwindow.catalogue_reviews import catalogue_reviews, visible_programmes
    from gradwindow.io import read_json
    from gradwindow.paths import PROGRAMS_PATH

    programmes = {p["id"]: p for p in read_json(PROGRAMS_PATH)["programs"]}
    reviews = catalogue_reviews()
    day = max(r.checked_on for r in reviews.values())
    visible = {r["id"] for r in visible_programmes(programmes, reviews, day)}
    for pid, r in reviews.items():
        if r.kind == "check-source" or day > r.recheck_on:
            assert pid in visible
        elif r.target_id and programmes[r.target_id].get("admissionStatus") != "paused":
            assert r.target_id in visible and pid not in visible
