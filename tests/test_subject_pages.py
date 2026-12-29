import json
from datetime import date
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from gradwindow import site

DAY = date(2030, 1, 1)
BASE = "https://example.org"
PROGRAMMES = {"p": "MSc Data Science", "joint": "Data Science and Law"}


def window(key, **fields):
    return {
        "id": key,
        "scopeType": "programme",
        "scopeId": "p",
        "universityId": key,
        "intake": "Fall 2030",
        "opensAt": "2029-09-01",
        "closesAt": "2030-02-12",
        "applicantCategories": ["abroad"],
        "round": "Main",
        "sourceUrl": "https://example.edu/source?a=1&b=2",
        "verifiedAt": "2029-12-01",
        **fields,
    }


def test_subject_comparison_requires_distinct_schools_and_live_programme_rounds():
    rows = [
        window("a"),
        window("b"),
        window("repeat", universityId="b"),
        window("early", closesAt="2030-01-01", deadlineSemantics="before"),
        window("group", scopeType="programme-group"),
        window("unrelated", scopeId="joint"),
    ]
    assert site.subject_windows(rows, PROGRAMMES, DAY) == {}
    rows.append(window("c", closesAt="2030-01-01"))
    topics = site.subject_windows(rows, PROGRAMMES, DAY)
    assert [r["id"] for r in topics["data-science"]] == ["c", "a", "b", "repeat"]


def test_subject_pages_link_rounds_and_keep_evidence(tmp_path):
    rows = [
        window("a", opensAt="2030-01-20", closesAt="2030-01-24"),
        window("b", opensAt="2030-01-10", closesAt="2030-02-02"),
        window("c", deadlineSemantics="before"),
    ]
    topics = site.subject_windows(rows, PROGRAMMES, DAY)
    urls = dict(
        site.generate_subject_pages(
            tmp_path,
            BASE,
            topics,
            {k: k + " & College" for k in "abc"},
            PROGRAMMES,
            {"abroad": "International"},
            {"c": {"text": "Form & fee", "sourceUrl": "https://example.edu/fee"}},
            DAY,
            "abc123",
        )
    )
    assert len(urls) == 3
    assert urls[BASE + "/subjects/data-science/"] == "2029-12-01"
    for url in urls:
        doc = tmp_path / url.removeprefix(BASE + "/") / "index.html"
        page = BeautifulSoup(doc.read_text(encoding="utf8"), "html.parser")
        assert page.select_one('link[rel="canonical"]')["href"] == url
        assert (
            urljoin(url, page.select_one('link[rel="stylesheet"]')["href"])
            == BASE + "/styles.css?v=abc123"
        )
        schema = json.loads(
            page.select_one('script[type="application/ld+json"]').string
        )[0]
        assert schema["name"] == page.h1.get_text()
        if "/guides/" in url:
            assert schema["@type"] == "WebPage"
            assert "Form & fee" in page.get_text()
        elif url.endswith("/subjects/"):
            assert page.select_one('a[href="./data-science/"]')
        else:
            assert [
                a["href"].split("#window-")[1]
                for a in page.select('a[href*="#window-"]')
            ] == ["c", "b", "a"]
            item = page.select_one(".month-deadlines li")
            assert "Before February 12, 2030" in item.get_text()
            assert "Applicants: International" in item.get_text()
            assert "c & College" in item.get_text()
            assert item.select_one('a[href="https://example.edu/fee"]')
            assert item.select_one('a[href="https://example.edu/source?a=1&b=2"]')


def test_empty_subject_directory_stays_out_of_sitemap(tmp_path):
    urls = site.generate_subject_pages(tmp_path, BASE, {}, {}, {}, {}, {}, DAY, None)
    assert urls == [(BASE + "/guides/masters-application-deadlines/", None)]
    assert "noindex, follow" in (tmp_path / "subjects/index.html").read_text(
        encoding="utf8"
    )
