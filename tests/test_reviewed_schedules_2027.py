from gradwindow.schedule_dates import schedule_dates_match


def test_same_year_application_period_checks_both_weekdays():
    dates = ["2027-01-06", "2027-01-13"]
    period = "January 6 (Wed) to January 13 (Wed) 2027"
    assert schedule_dates_match(period, dates)
    for token in ("6", "13", "2027", "Wed"):
        assert not schedule_dates_match(period.replace(token, "Tue", 1), dates)
    assert not schedule_dates_match(period, ["2026-01-06", dates[1]])


def test_korean_online_submission_cannot_use_interview_dates():
    dates = ["2027-04-06", "2027-04-13"]
    text = "온라인 입학원서 접수 … 2027. 4. 6.(화) ~ 4. 13.(화) 17:00마감"
    assert schedule_dates_match(text, dates)
    for token in ("입학원서", "2027", "13", "화"):
        assert not schedule_dates_match(text.replace(token, "수", 1), dates)
    assert not schedule_dates_match(text, [dates[0], "2028-04-13"])


def test_dedp_yearly_rule_needs_the_same_anchored_round():
    dates = ["2026-11-01", "2027-01-15"]
    rule = "The master’s application is open from November 1 to January 15 each year."
    current = (
        "for the Spring 2028 cohort is now open. The application deadline "
        "is January 15, 2027, at 11:59 PM ET."
    )
    assert schedule_dates_match(current + " … " + rule, dates)
    for token in ("Spring 2028", "2027", "November 1", "each year"):
        assert not schedule_dates_match(
            (current + " … " + rule).replace(token, ""), dates
        )
    assert not schedule_dates_match(rule, dates)
    assert not schedule_dates_match(current, dates)
    assert not schedule_dates_match(
        current + " … " + rule, ["2027-11-01", "2028-01-15"]
    )
