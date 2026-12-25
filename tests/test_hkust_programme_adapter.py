from __future__ import annotations

import pytest

from gradwindow.programme_adapters.hkust import APPLICATION_URL, HKUSTAdapter

CATALOG_HTML = """
<div>
  <a href="/pgprog/2026-27/msc-ai/">Computer Science and Engineering Artificial Intelligence MSc</a>
</div>
"""

DETAIL_HTML = """
<html><body>
GENERAL INFORMATION
Award Title Master of Science in Artificial Intelligence
Award Title (Chinese) 理學碩士 ( 人工智能 )
Program Short Name MSc(AI)
Offering Unit Department of Computer Science and Engineering
Program Advisor Program Director
Website https://seng.hkust.edu.hk/msc/ai
Enquiry mscai@ust.hk
APPLICATION
Apply online before the application deadlines.
Application Deadlines
For 2026/27 Fall Term Intake (commencing in Sep 2026):
Non-local Applicants* Full-time: 1 Nov 2025 (Round 1); 1 Jan 2026 (Round 2); 1 Mar 2026 (Round 3)
Local Applicants Full-time: 1 Nov 2025 (Round 1); 1 Jan 2026 (Round 2); 1 Mar 2026 (Round 3)
Admissions is on rolling basis.
Back Privacy
</body></html>
"""


def test_hkust_adapter_extracts_catalog_and_deadline_candidates() -> None:
    adapter = HKUSTAdapter(
        minimum_expected_programmes=1, detail_workers=1, cycle_start_year=2026
    )

    def fetcher(url: str) -> str:
        if "print_result.php" in url:
            return CATALOG_HTML
        return DETAIL_HTML

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert catalog.application_opens_at is None
    assert "year=2026-27" in adapter.catalog_url
    assert [item.id for item in catalog.programmes] == [
        "hkust-artificial-intelligence-msc"
    ]
    programme = catalog.programmes[0]
    assert programme.name == "Master of Science in Artificial Intelligence"
    assert programme.degree_type == "MSc"
    assert programme.faculty == "Department of Computer Science and Engineering"
    assert programme.application_url == "https://seng.hkust.edu.hk/msc/ai"
    assert programme.parse_status == "parsed"
    assert [
        (w.round, w.closes_at, w.applicant_categories, w.opens_at)
        for w in programme.windows
    ] == [
        ("Round 1", "2025-11-01", ["hkust-non-local"], None),
        ("Round 2", "2026-01-01", ["hkust-non-local"], None),
        ("Round 3", "2026-03-01", ["hkust-non-local"], None),
        ("Round 1", "2025-11-01", ["hkust-local"], None),
        ("Round 2", "2026-01-01", ["hkust-local"], None),
        ("Round 3", "2026-03-01", ["hkust-local"], None),
    ]


def test_hkust_adapter_targets_current_cycle_without_breaking_fixture_cycle() -> None:
    adapter = HKUSTAdapter(minimum_expected_programmes=1, detail_workers=1)
    catalog_html = CATALOG_HTML.replace("2026-27", "2027-28")
    detail_html = (
        DETAIL_HTML.replace("2026/27", "2027/28")
        .replace("Sep 2026", "Sep 2027")
        .replace("Nov 2025", "Nov 2026")
        .replace("Jan 2026", "Jan 2027")
        .replace("Mar 2026", "Mar 2027")
    )

    def fetcher(url: str) -> str:
        return catalog_html if "print_result.php" in url else detail_html

    catalog = adapter.parse_catalog_from_fetcher(fetcher)

    assert catalog.application_opens_at is None
    assert catalog.programmes[0].windows[0].intake == "September 2027"
    assert catalog.programmes[0].windows[0].closes_at == "2026-11-01"


def test_old_cycle_detail_is_not_relabelled_as_current_cycle() -> None:
    adapter = HKUSTAdapter(minimum_expected_programmes=1, detail_workers=1)

    def fetcher(url: str) -> str:
        if "print_result.php" in url:
            return CATALOG_HTML.replace("2026-27", "2027-28")
        return DETAIL_HTML

    catalog = adapter.parse_catalog_from_fetcher(fetcher)
    assert catalog.programmes[0].windows == []


def parse_fall(block, start="Sep 2027", url=APPLICATION_URL):
    adapter = HKUSTAdapter(minimum_expected_programmes=1)
    course = adapter.parse_catalog(
        CATALOG_HTML.replace("2026-27", "2027-28")
    ).programmes[0]
    html = f"""
      Website https://seng.hkust.edu.hk/msc/ai Enquiry
      APPLICATION <a href="{url}">Apply online</a> before the application deadlines.
      Application Deadlines For 2027/28 Fall Term Intake (commencing in {start}):
      {block}
      Back Privacy
    """
    return adapter._parse_detail(course, html)


def test_hkust_binds_exact_excerpt_to_correct_status_and_portal():
    course = parse_fall(
        "Non-local Applicants* Full-time: 1 Jun 2027 Part-time: 1 Jun 2027 "
        "Local Applicants Full-time: 30 Jun 2027 Part-time: 30 Jun 2027 "
        "For 2026/27 Spring Term Intake (commencing in Feb 2027): "
        "Local Applicants Full-time: 1 Jan 2027"
    )
    nonlocal_window, local = course.windows
    assert nonlocal_window.applicant_categories == ["hkust-non-local"]
    assert nonlocal_window.closes_at == "2027-06-01"
    assert local.applicant_categories == ["hkust-local"]
    assert local.closes_at == "2027-06-30"
    assert course.application_url == APPLICATION_URL
    for window in course.windows:
        assert window.deadline_semantics == "before"
        assert not window.opens_at
        evidence = window.deadline_evidence
        assert evidence.basis == "exact"
        assert evidence.source_url == course.source_url
        assert evidence.excerpt in course.deadline_text
        assert "For 2027/28 Fall" in evidence.excerpt
        assert "Spring Term" not in evidence.excerpt
    assert local.deadline_evidence.date_text == "30 Jun 2027"


def test_hkust_non_local_only_and_non_september_commencement():
    (window,) = parse_fall(
        "Non-local Applicants* Full-time: 1 Jun 2027", "Aug 2027"
    ).windows
    assert window.intake == "August 2027"
    assert window.applicant_categories == ["hkust-non-local"]
    assert not parse_fall(
        "Non-local Applicants* Full-time: 1 Jun 2027", "Sep 2026"
    ).windows


def test_hkust_does_not_invent_local_rounds_or_import_diploma_deadlines():
    course = parse_fall(
        "PGD Non-local Applicants* Part-time: 3 Feb 2027 "
        "Local Applicants Part-time: 4 Feb 2027 "
        "MSc Non-local Applicants* Full-time: 1 Apr 2027 (Round 1); 1 Jun 2027 (Round 2) "
        "Local Applicants Full-time: 15 May 2027 (Round 1)"
    )
    assert [(w.round, w.closes_at) for w in course.windows] == [
        ("Round 1", "2027-04-01"),
        ("Round 2", "2027-06-01"),
        ("Round 1", "2027-05-15"),
    ]


def test_hkust_keeps_different_mode_cutoffs_and_priority_out_of_shared_approval():
    course = parse_fall(
        "Non-local Applicants* Full-time: 28 Feb 2027 Part-time: 2 May 2027 "
        "Admissions is on rolling basis. Priority Round application of HKUST Business School "
        "for 2027/28 Fall Term Intake opens from 2 Jul 2026 to 15 Aug 2026."
    )
    assert [(w.round, w.closes_at) for w in course.windows] == [
        ("Full-time", "2027-02-28"),
        ("Part-time", "2027-05-02"),
    ]
    assert all(w.deadline_evidence.basis == "scope-unconfirmed" for w in course.windows)
    local = parse_fall(
        "Local Applicants Full-time: 1 Apr 2027 (Round 2) "
        "Part-time: 1 Apr 2027 (Round 2); 1 Jun 2027 (Round 3)"
    )
    assert [w.round for w in local.windows] == ["Round 2", "Part-time Round 3"]


@pytest.mark.parametrize("suffix", [" Scholarship opens 1 Jan 2027", " (Round 2"])
def test_hkust_malformed_or_mixed_signals_cannot_establish_a_cutoff(suffix):
    course = parse_fall("Local Applicants Full-time: 1 Apr 2027" + suffix)
    assert all(w.deadline_evidence.basis == "scope-unconfirmed" for w in course.windows)
    assert not any(w.closes_at == "2027-01-01" for w in course.windows)


@pytest.mark.parametrize(
    "block",
    [
        "Local Applicants Full-time: 1 Apr 2025",
        "Local Applicants Full-time: 1 Apr 2027 Full-time: 1 May 2027",
        "Local Applicants Full-time: 1 Apr 2027 Local Applicants Full-time: 1 May 2027",
        "Local Applicants Full-time: 1 Apr 2027 For 2027/28 Fall Term Intake "
        "(commencing in Sep 2027): Local Applicants Full-time: 1 May 2027",
    ],
)
def test_hkust_unrelated_year_or_conflicting_scope_is_not_used(block):
    assert parse_fall(block).windows == []


def test_hkust_does_not_follow_an_unverified_application_link():
    course = parse_fall(
        "Local Applicants Full-time: 1 Jun 2027", url="https://unrelated.example/apply"
    )
    assert course.application_url == "https://seng.hkust.edu.hk/msc/ai"
    assert course.windows[0].deadline_evidence.basis == "scope-unconfirmed"


def mixed_awards(title, note, prefix=""):
    adapter = HKUSTAdapter(minimum_expected_programmes=1)
    (seed,) = adapter.parse_catalog(
        CATALOG_HTML.replace("2026-27", "2027-28")
    ).programmes
    html = f"""
    GENERAL INFORMATION Award Title {title} Award Title (Chinese) 例
    Remarks {note} INTRODUCTION Program requirements
    APPLICATION <a href="{APPLICATION_URL}">Apply online</a> before the application deadlines.
    Application Deadline For 2027/28 Fall Term Intake (commencing in Sep 2027):
    {prefix} Non-local Applicants* Full-time: 15 Feb 2027 (Round 2)
    Local Applicants Full-time: 1 Apr 2027 (Round 2)
    Admissions is on rolling basis. Back Privacy
    """
    return adapter._parse_detail(seed, html)


@pytest.mark.parametrize(
    ("awards", "note", "degree", "subject", "expected", "prefix"),
    [
        (
            "Master of Science in Robotics Master of Engineering in Robotics",
            "MSc program is not open for admission.",
            "MEng",
            "Master of Engineering in Robotics",
            "hkust-robotics-master-of-engineering-in-robotics-msc",
            "",
        ),
        (
            "Master of Science in Cities Master of Engineering in Cities",
            "MEng program is only available for current MSc(DISC) students and is not open for new admission.",
            "MSc",
            "Master of Science in Cities",
            "hkust-cities-master-of-engineering-in-cities-msc",
            "",
        ),
        (
            "Postgraduate Diploma in Social Science Master of Arts in Social Science",
            "PGD program is not available for new admission.",
            "MA",
            "Master of Arts in Social Science",
            "hkust-msc-ai",
            "",
        ),
        (
            "Postgraduate Diploma in Management Master of Science in Management",
            "",
            "MSc",
            "Master of Science in Management",
            "hkust-msc-ai",
            "PGD Non-local Applicants* Part-time: 12 Jan 2027 MSc",
        ),
    ],
)
def test_hkust_uses_direct_entry_award_without_changing_ids(
    awards, note, degree, subject, expected, prefix
):
    course = mixed_awards(awards, note, prefix)
    assert (course.id, course.name, course.degree_type) == (expected, subject, degree)
    assert [w.closes_at for w in course.windows] == ["2027-02-15", "2027-04-01"]
    assert all(w.deadline_evidence.basis == "exact" for w in course.windows)


@pytest.mark.parametrize(
    "awards",
    [
        "Master of Science in Robotics Master of Engineering in Robotics",
        "Postgraduate Diploma in Management Master of Science in Management",
    ],
)
def test_hkust_mixed_awards_require_current_proof_of_admission_scope(awards):
    course = mixed_awards(awards, "New admission criteria to be confirmed.")
    assert course.name == awards
    assert course.windows
    assert all(w.deadline_evidence.basis == "scope-unconfirmed" for w in course.windows)
