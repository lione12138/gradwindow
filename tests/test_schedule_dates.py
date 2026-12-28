import pytest

from gradwindow.content import evidence_matches_target_dates
from gradwindow.schedule_dates import schedule_dates_match
from gradwindow.schedule_renewal import reviewed_range
from gradwindow.window_reviews import observation_fingerprint

SPANISH = (
    "Inicia a las 10:00 horas del 2 de febrero y finaliza a las 19:00 horas del "
    "15 de febrero de 2027."
)
SNU = "February 25 (Thur), 2027 10AM ~ March 12 (Fri), 2027 5PM"
TOHOKU = "Tuesday, March 23 - Monday, April 12, 2027"
KAIST = "January 7 - February 5, 2027"


def test_hokkaido_general_selection_needs_the_formal_period_and_eligibility_group():
    text = (
        "4. Application Period\nApplication Period: January 5 – 8, 2027\n"
        "Applicants who fall under (1) through (8)"
    )
    dates = ["2027-01-05", "2027-01-08"]
    assert not evidence_matches_target_dates(text, dates)
    assert schedule_dates_match(text, dates)
    assert not schedule_dates_match(text, dates[::-1])
    for near_miss in (
        "January 5 – 8, 2027",
        "Application Period: January 5 – 8, 2027",
        text.replace("4. Application Period", "3. Pre-assessment of Eligibility"),
        text.replace("4. Application Period", "4. Scholarship Application Period"),
        text.replace("4. Application Period", "4. Application Documents"),
        text.replace("Application Period:", "Payment Period:"),
        text.replace("(1) through (8)", "(9) or (10)"),
        text.replace(" – ", " … "),
        text.replace("January", "February"),
        text.replace("5 – 8", "5 – 18"),
        text.replace("5 – 8", "6 – 8"),
        text.replace(", 2027", ""),
        text.replace("2027", "2028"),
    ):
        assert not schedule_dates_match(near_miss, dates)
    assert not schedule_dates_match(text, ["2026-01-05", dates[1]])
    assert not schedule_dates_match(text, [dates[0], "2027-02-08"])


def test_ucas_following_autumn_requires_the_same_cycle_and_submission_wording():
    text = (
        "You can apply to UCAS from 1 September for entry the following autumn, "
        "but remember you can start doing your research, attending open days, "
        "and preparing your personal statement earlier than this. "
        "The standard deadline for applications is 13 January 2027 18:00 (UK time)"
    )
    dates = ["2026-09-01", "2027-01-13"]
    assert schedule_dates_match(text, dates)
    assert not evidence_matches_target_dates(text, dates)
    assert not schedule_dates_match(text.replace("apply to", "register with"), dates)
    assert not schedule_dates_match(text.replace("standard", "scholarship"), dates)
    assert not schedule_dates_match(text.replace("2027", "2028"), dates)
    assert not schedule_dates_match(text, ["2025-09-01", dates[1]])
    assert not schedule_dates_match(text, [dates[0], "2027-01-14"])


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        ("From 15/01/2027 to 16/03/2027", "2027-01-15", "2027-03-16"),
        ("01.12.2026 until 28.02.2027", "2026-12-01", "2027-02-28"),
        ("2026.12.22 - 2027.01.13", "2026-12-22", "2027-01-13"),
        ("February 8th to March 23rd, 2027", "2027-02-08", "2027-03-23"),
        (SPANISH, "2027-02-02", "2027-02-15"),
        (SNU, "2027-02-25", "2027-03-12"),
        (TOHOKU, "2027-03-23", "2027-04-12"),
        (KAIST, "2027-01-07", "2027-02-05"),
    ],
)
def test_only_the_reviewed_schedule_matcher_accepts_explicit_pairs(text, first, last):
    assert not evidence_matches_target_dates(text, [first, last])
    assert schedule_dates_match(text, [first, last])
    assert not schedule_dates_match(text, [last, first])
    assert not schedule_dates_match(text.replace("2027", "2028"), [first, last])


@pytest.mark.parametrize(
    ("text", "first", "last"),
    [
        ("01/02/2027 to 12/03/2027", "2027-02-01", "2027-03-12"),
        ("12/04/2027 … 28/5/2027", "2027-04-12", "2027-05-28"),
        ("01.12.2026 until 28/02/2027", "2026-12-01", "2027-02-28"),
        ("December 22 - January 13, 2027", "2026-12-22", "2027-01-13"),
        ("January 7 - February 5, 2027", "2026-01-07", "2027-02-05"),
        ("January 7 - February 5", "2027-01-07", "2027-02-05"),
        ("January 7 … February 5, 2027", "2027-01-07", "2027-02-05"),
        (SNU.replace("Thur", "Fri"), "2027-02-25", "2027-03-12"),
        (TOHOKU.replace("Monday", "Wednesday"), "2027-03-23", "2027-04-12"),
        (SPANISH.replace("finaliza", "inicia"), "2027-02-02", "2027-02-15"),
    ],
)
def test_no_ambiguous_order_missing_year_or_conflicting_weekdays(text, first, last):
    assert not schedule_dates_match(text, [first, last])


def test_monitor_extension_requires_the_original_active_approved_scope():
    url = "https://example.edu/apply"
    row = dict(
        id="one",
        universityId="uni",
        scopeId="msc",
        scopeType="programme",
        sourceUrl=url,
        opensAt="2027-01-07",
        closesAt="2027-02-05",
    )
    proof = dict(
        method="reviewed-schedule",
        reviewedBy="reviewer",
        checkedAt="2027-01-10T01:00:00Z",
        observations={"one": observation_fingerprint(row)},
        programmeId="msc",
        universityId="uni",
        sourceUrl=url,
        monitorHash="c" * 64,
        evidence=[dict(sourceUrl=url, excerpt=KAIST)],
    )
    check = dict(
        checkedAt="2027-02-01T01:00:00Z",
        contentHash=proof["monitorHash"],
        url=url,
        httpStatus=200,
        truncated=False,
    )
    assert reviewed_range(row, proof, check, KAIST)
    assert not reviewed_range(row, None, check, KAIST)
    assert not reviewed_range(row, proof | dict(evidence=[]), check, KAIST)
    assert not reviewed_range(row | dict(round="other"), proof, check, KAIST)
    for change in (
        dict(checkedAt="2027-02-06T01:00:00Z"),
        dict(pendingContentHash="d" * 64),
        dict(contentHash="d" * 64),
        dict(url=url + "/redirect"),
        dict(truncated=True),
    ):
        assert not reviewed_range(row, proof, check | change, KAIST)
