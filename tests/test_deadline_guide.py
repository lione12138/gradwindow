from urllib.parse import urljoin

from bs4 import BeautifulSoup

from gradwindow.deadline_guide import render_deadline_guide


def test_guide_links_resolve_from_nested_page_without_javascript():
    guide = BeautifulSoup(render_deadline_guide(), "html.parser")
    assert not guide.select("main, h1, script")
    base = "https://gradwindow.com/guides/masters-application-deadlines/"
    links = {urljoin(base, link["href"]) for link in guide.select("a[href]")}
    assert {
        "https://gradwindow.com/subjects/",
        "https://gradwindow.com/#application-board",
        "https://gradwindow.com/calendar.html",
        "https://gradwindow.com/sources.html",
    } <= links


def test_guide_explains_date_basis_and_school_calendar_limits():
    guide = BeautifulSoup(render_deadline_guide(), "html.parser")
    labels = {tag.get_text(strip=True) for tag in guide.select("strong")}
    assert {
        "Verified official window.",
        "Official recurring policy.",
        "Unofficial estimate.",
    } <= labels
    calendar = guide.select_one('a[href="../../calendar.html"]').find_parent("p")
    text = " ".join(calendar.get_text().split())
    assert "leaves out estimates" in text
    assert "preceding day" in text
