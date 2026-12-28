from datetime import date

import pytest

from gradwindow.opening_rechecks import review_openings

DAY = date(2026, 12, 28)
SCHOOLS = [{"id": "u", "officialDomains": ["example.edu"]}]
URL = "https://example.edu/apply"
ROW = {"id": "a", "universityId": "u", "sourceUrl": URL, "closesAt": "2027-01-15"}


def test_review_proposals_group_pages_and_never_fill_a_missing_opening():
    seen = []

    def check(target, previous, capture):
        assert capture and previous is None
        seen.append(target)
        return dict(
            url=URL,
            status="ok",
            httpStatus=200,
            contentHash="hash",
            evidenceContext={
                "excerpt": "Applications from 15 November 2026 to 15 January 2027"
            },
        )

    rows = [
        ROW,
        ROW | {"id": "b"},
        ROW | {"id": "c", "closesAt": "2026-12-28", "deadlineSemantics": "before"},
    ]
    proposals = dict(
        a="2026-11-15", b="2026-11-10", c="2026-11-10", retired="2026-11-10"
    )
    output = review_openings(proposals, rows, SCHOOLS, DAY, check=check)
    assert len(seen) == 1 and set(output) == {"a", "b"}
    assert output["a"]["status"] == "review"
    assert output["b"]["status"] == "check-text"
    assert all("opensAt" not in v for v in rows)


@pytest.mark.parametrize(
    "change",
    [
        {"truncated": True},
        {"url": URL + "/other"},
        {"status": "blocked"},
        {"contentHash": ""},
    ],
)
def test_incomplete_checks_cannot_verify_a_proposal(change):
    def check(*_):
        return (
            dict(
                url=URL,
                status="ok",
                httpStatus=200,
                contentHash="hash",
                evidenceContext={"excerpt": "15 November 2026 to 15 January 2027"},
            )
            | change
        )

    output = review_openings({"a": "2026-11-15"}, [ROW], SCHOOLS, DAY, check=check)
    assert output["a"]["status"] == "unavailable"
    assert not output["a"]["excerpt"]


def test_rejects_unofficial_or_invalid_proposals_before_fetching():
    for url, opening in [("https://other.example/", "2026-11-15"), (URL, "2027-01-15")]:
        with pytest.raises(ValueError):
            review_openings(
                {"a": opening},
                [ROW | {"sourceUrl": url}],
                SCHOOLS,
                DAY,
                check=lambda *_: pytest.fail("network"),
            )


def test_proposal_may_point_only_to_an_existing_reviewed_school_source():
    alternate = "https://department.example.edu/notice"
    row = ROW | {
        "evidence": [
            {"sourceUrl": URL, "excerpt": "original"},
            {"sourceUrl": alternate, "excerpt": "secondary"},
            {"sourceUrl": "https://other.example/apply", "excerpt": "external"},
            {"sourceUrl": alternate, "excerpt": "  "},
        ]
    }
    proposal = {"opensAt": "2026-11-15", "evidenceIndex": 1}
    calls = []

    def check(target, previous, capture):
        calls.append(target["homepageUrl"])
        return {"url": target["homepageUrl"], "status": "blocked"}

    result = review_openings({"a": proposal}, [row], SCHOOLS, DAY, check=check)
    assert result["a"]["sourceUrl"] == alternate
    assert result["a"]["status"] == "unavailable"
    assert row["sourceUrl"] == URL
    for index in [-1, 2, 3, 4, True, "1"]:
        with pytest.raises(ValueError):
            review_openings(
                {"a": proposal | {"evidenceIndex": index}},
                [row],
                SCHOOLS,
                DAY,
                check=check,
            )
    with pytest.raises(ValueError):
        review_openings(
            {"a": proposal | {"sourceUrl": URL}}, [row], SCHOOLS, DAY, check=check
        )
    assert calls == [alternate]
