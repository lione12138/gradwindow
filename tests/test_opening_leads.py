from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from gradwindow.opening_leads import daily_pages, scan_pages

TODAY = date(2026, 12, 28)
URL = "https://grad.example.edu/admissions"
SCHOOLS = [{"id": "uni", "officialDomains": ["example.edu"]}]
ROWS = [
    {"id": "a", "closesAt": "2027-06-18"},
    {"id": "b", "closesAt": "2027-09-09"},
]


def group(url=URL):
    return {"universityId": "uni", "sourceUrl": url, "deadlineIds": ["a", "b"]}


def page(text, **kwargs):
    return SimpleNamespace(
        **(
            {
                "body": f"<main>{text}</main>",
                "final_url": URL,
                "status_code": 200,
                "truncated": False,
                "content_type": "text/html",
            }
            | kwargs
        )
    )


def test_rotation_is_bounded_and_reaches_small_and_large_schools():
    pages = [group(URL + str(i)) for i in range(219)]
    seen = []
    for i in range(13):
        batch = daily_pages(pages, TODAY + timedelta(days=i))
        assert len(batch) <= 18
        seen.extend(batch)
    assert sorted(r["sourceUrl"] for r in seen) == sorted(r["sourceUrl"] for r in pages)
    assert (
        sum(len(daily_pages(pages[:1], TODAY + timedelta(days=i))) for i in range(7))
        == 1
    )
    assert not daily_pages([], TODAY)


@pytest.mark.parametrize(
    "opening",
    [
        "Applications for September 2027 entry open on 17 September 2026.",
        "Applications opened on September 17, 2026.",
        "Applications open: 2026-09-17.",
        "申请开放日期：2026年9月17日。",
    ],
)
def test_leads_are_page_level_and_never_assign_an_opening_to_a_record(opening):
    calls = []

    def fetch(url):
        calls.append(url)
        return page(opening + " Deadline: 18 June 2027.")

    result = scan_pages([group()], ROWS, SCHOOLS, fetch)[0]
    assert calls == [URL]
    assert result["status"] == "review"
    assert result["visibleDeadlineIds"] == ["a"]
    assert result["possibleOpenings"] == ["2026-09-17"]
    assert "opensAt" not in result and all("opensAt" not in r for r in ROWS)


@pytest.mark.parametrize(
    "opening",
    [
        "Applications open in September 2026.",
        "Applications open on 31 February 2026.",
        "Applications are now open.",
        "Scholarship applications open on 17 September 2026.",
        "Applications open on 19 June 2027.",
        "Applications open on 17 September.",
        "Applications may open on 17 September 2026.",
        "Application policy in effect from 17 September 2026.",
    ],
)
def test_partial_unrelated_or_late_dates_do_not_trigger_a_lead(opening):
    result = scan_pages(
        [group()], ROWS, SCHOOLS, lambda _: page(opening + " Deadline: 18 June 2027.")
    )
    assert result[0]["status"] == "no-lead"


def test_unmatched_deadline_and_incomplete_sources_never_trigger_review():
    valid = "Applications open on 17 September 2026. Deadline: 18 June 2027."
    for response in [
        page(valid[:-6]),
        page(valid, truncated=True),
        page(valid, status_code=403),
        page(valid, final_url="https://elsewhere.example.edu"),
        page(valid, content_type="application/pdf"),
    ]:
        assert (
            scan_pages([group()], ROWS, SCHOOLS, lambda _, page=response: page)[0][
                "status"
            ]
            != "review"
        )

    def fail(url):
        raise AssertionError(url)

    for bad in [
        "http://grad.example.edu/",
        "https://example.edu.evil.test/",
        "https://u@example.edu/",
        "https://example.edu:8181/",
    ]:
        assert scan_pages([group(bad)], ROWS, SCHOOLS, fail)[0]["status"] == "untrusted"
