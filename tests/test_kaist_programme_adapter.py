import pytest

from gradwindow import monitor
from gradwindow.content import evidence_matches_target_dates
from gradwindow.http_client import FetchedPage
from gradwindow.programme_adapters.kaist import (
    APPLICATION_URL,
    CATALOG_URL,
    TIMELINE_URL,
    KAISTAdapter,
)

CATALOGUE = """<h4>College of Engineering</h4><li><h5 class="h-accordion-tit"><span>Computer Science</span><a href="https://cs.kaist.ac.kr/"></a></h5><div>Offered Degrees Master's Ph.D.</div></li>"""
SPRING = "Spring 2027 Entry: <span>August 18 – September 1, 2026</span>"
FALL = "Fall 2027&nbsp;Entry: <span>January 7 - February 5, 2027</span>"
TIMELINE = (
    "<ul><li><b>KAIST International Graduate Admission</b><ul>"
    f"<li>{SPRING}</li><li>{FALL}</li></ul></li>"
    "<li><b>Global Korea Scholarship</b><ul><li>University Track: TBA</li></ul></li></ul>"
)


def test_kaist_parses_programmes_and_exact_spring_window() -> None:
    catalog = KAISTAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
        lambda url: {CATALOG_URL: CATALOGUE, TIMELINE_URL: TIMELINE}[url]
    )
    programme = catalog.programmes[0]
    assert programme.id == "kaist-computer-science-master"
    assert len(programme.windows) == 1
    assert (programme.windows[0].opens_at, programme.windows[0].closes_at) == (
        "2026-08-18",
        "2026-09-01",
    )


def _monitor(monkeypatch, html=TIMELINE, **overrides):
    raw = html.encode()
    page = FetchedPage(
        html, raw, TIMELINE_URL, 200, "text/html", "utf-8", len(raw), False
    )
    monkeypatch.setattr(monitor, "fetch_page", lambda *_args, **_kwargs: page)
    record = {
        "id": "kaist-physics-master-2027",
        "scopeId": "kaist-physics-master",
        "scopeType": "programme",
        "universityId": "kaist",
        "applicationUrl": APPLICATION_URL,
        "sourceUrl": TIMELINE_URL,
        "intake": "Fall 2027",
        "round": "International graduate application",
        "applicantCategories": ["international-students"],
        "opensAt": "2027-01-07",
        "closesAt": "2027-02-05",
        **overrides,
    }
    return monitor.check_university(
        {"homepageUrl": TIMELINE_URL, "evidenceRecords": [record]}, None, True
    )


def test_kaist_monitors_fall_independently_from_spring_and_gks(monkeypatch):
    result = _monitor(monkeypatch)
    assert result["status"] == "ok"
    text = result["evidenceByRecord"]["kaist-physics-master-2027"]["excerpt"]
    assert "Fall 2027 Entry" in text and "January 7" in text
    assert "Spring" not in text and "Scholarship" not in text
    assert evidence_matches_target_dates(text, ["2027-01-07", "2027-02-05"])


def test_kaist_spring_uses_the_prior_calendar_year(monkeypatch):
    result = _monitor(
        monkeypatch,
        intake="Spring 2027",
        round="Spring admission",
        opensAt="2026-08-18",
        closesAt="2026-09-01",
    )
    text = result["evidenceByRecord"]["kaist-physics-master-2027"]["excerpt"]
    assert "Spring 2027 Entry" in text and "Fall" not in text
    assert evidence_matches_target_dates(text, ["2026-08-18", "2026-09-01"])


@pytest.mark.parametrize(
    "html",
    [
        TIMELINE.replace("January 7", "January 8"),
        TIMELINE.replace(FALL, FALL + "</li><li>Fall 2027 Entry: revised"),
        TIMELINE.replace(FALL, "TBA").replace("University Track: TBA", FALL),
        TIMELINE.replace("Fall 2027", "Fall 2028"),
        TIMELINE.replace("February 5", "February 30"),
        TIMELINE.replace("February 5", "January 1"),
        TIMELINE.replace("February 5, 2027", "February 5, 2026"),
        TIMELINE.replace("International Graduate", "Domestic Graduate"),
    ],
)
def test_kaist_rejects_changed_or_ambiguous_timeline(monkeypatch, html):
    result = _monitor(monkeypatch, html)
    assert result["status"] == "error"
    assert "evidenceByRecord" not in result


@pytest.mark.parametrize(
    "change",
    [
        {"applicantCategories": ["all"]},
        {"round": "GKS"},
        {"deadlineSemantics": "before"},
        {"intake": "Spring 2027"},
        {"scopeType": "programme-group"},
    ],
)
def test_kaist_rejects_wrong_route(monkeypatch, change):
    assert _monitor(monkeypatch, **change)["status"] == "error"


def test_kaist_catalogue_refuses_conflicting_periods():
    html = TIMELINE.replace(SPRING, SPRING + "</li><li>" + SPRING.replace("18", "19"))
    with pytest.raises(ValueError, match="KAIST"):
        KAISTAdapter(minimum_expected_programmes=1).parse_catalog_from_fetcher(
            lambda url: {CATALOG_URL: CATALOGUE, TIMELINE_URL: html}[url]
        )
