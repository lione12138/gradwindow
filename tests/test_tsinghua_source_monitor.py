import json

import pytest

from gradwindow.frontend import _official_cutoff
from gradwindow.http_client import DEFAULT_USER_AGENT, FetchedPage
from gradwindow.io import read_json, write_json
from gradwindow.monitor import check_university
from gradwindow.programme_adapters.tsinghua import catalog_query_url
from gradwindow.source_monitor import monitor_application_sources

URL = catalog_query_url("catalog-2027", "080")
SCHEDULE = "第二批次：2027年01月01日8:00—2027年02月22日14:00（北京时间）"


def field(code, name):
    return {
        "yjfxdm": code,
        "yjfxywmc": name,
        "bmsjms": "第一批次：即日起至2026年12月15日17:00（北京时间） " + SCHEDULE,
        "bmjssjyw": "Application Deadline:2027-02-22 14:00:00",
    }


def school():
    return {
        "xxbm": "catalog-2027",
        "zsnd": "2027",
        "yxsdm": "080",
        "zslx": "1",
        "zsmlYxs": [
            {
                "zsyxsdm": "080",
                "exportZsmlYxZys": [
                    {
                        "zszydm": "130100",
                        "exportZsmlYxZyYjfxs": [
                            field("01", "Art History"),
                            field("02", "Design"),
                        ],
                    }
                ],
            }
        ],
    }


def page(data):
    body = json.dumps({"code": 200, "datas": data})
    return FetchedPage(
        body,
        body.encode(),
        URL,
        200,
        "application/json;charset=UTF-8",
        "utf-8",
        len(body),
        False,
    )


def record(code):
    pid = f"tsinghua-080-130100-{code}-master"
    return dict(
        id=code,
        scopeId=pid,
        scopeType="programme",
        universityId="tsinghua-university",
        sourceUrl=URL,
        intake="Autumn 2027",
        round="Round 2",
        applicantCategories=["international-students"],
        opensAt="2027-01-01",
        closesAt="2027-02-22",
        dataStatus="official",
        evidence=f"{pid} | {SCHEDULE}",
    )


def test_one_request_for_two_tracks_with_identical_dates(tmp_path, monkeypatch):
    calls = []
    data = school()

    def fetch(url, **kwargs):
        calls.append((url, kwargs))
        return page(data)

    monkeypatch.setattr("gradwindow.monitor.fetch_page", fetch)
    path = tmp_path / "applications.json"
    state = tmp_path / "state.json"
    write_json(path, {"applications": [record("01"), record("02")]})
    assert monitor_application_sources(path, state)["ok"] == 2
    assert len(calls) == 1 and calls[0][0] == URL
    assert calls[0][1]["accept"] == "application/json"
    assert calls[0][1]["user_agent"] == DEFAULT_USER_AGENT
    evidence = tmp_path / "evidence" / "tsinghua-university.json"
    snapshots = read_json(evidence)["snapshots"]
    for code, name, other in (
        ("01", "Art History", "Design"),
        ("02", "Design", "Art History"),
    ):
        excerpt = snapshots[code]["excerpt"]
        assert name in excerpt and SCHEDULE in excerpt and other not in excerpt
        assert "evidenceByRecord" not in read_json(state)["applications"][code]
    data["yxsxxs"] = [{"zsyxsdm": "999"}]
    fields = data["zsmlYxs"][0]["exportZsmlYxZys"][0]["exportZsmlYxZyYjfxs"]
    fields.reverse()
    monitor_application_sources(path, state)
    assert not read_json(state)["applications"]["01"]["pendingContentHash"]
    fields[1]["bmsjms"] = fields[1]["bmsjms"].replace("22日", "21日")
    fields[1]["bmjssjyw"] = "Application Deadline:2027-02-21 14:00:00"
    assert not monitor_application_sources(path, state)["changed"]
    assert monitor_application_sources(path, state)["changed"]
    assert (
        read_json(evidence)["snapshots"]["01"]["excerpt"] == snapshots["01"]["excerpt"]
    )


@pytest.mark.parametrize(
    "bad",
    [
        "redirect",
        "html",
        "truncated",
        "wrong-school",
        "year",
        "catalog",
        "type",
        "empty",
        "duplicate",
        "invalid-major",
        "invalid-track",
        "array",
        "track",
    ],
)
def test_reject_invalid_catalogue_without_losing_previous_observation(monkeypatch, bad):
    data = school()
    if bad == "wrong-school":
        data["zsmlYxs"][0]["zsyxsdm"] = "999"
    if bad == "year":
        data["zsnd"] = "2026"
    if bad == "catalog":
        data["xxbm"] = "unrelated"
    if bad == "type":
        data["zslx"] = "2"
    if bad == "empty":
        data["zsmlYxs"] = []
    if bad == "duplicate":
        data["zsmlYxs"] *= 2
    if bad == "invalid-major":
        data["zsmlYxs"][0]["exportZsmlYxZys"] = [None]
    if bad == "invalid-track":
        data["zsmlYxs"][0]["exportZsmlYxZys"][0]["exportZsmlYxZyYjfxs"] = [None]
    if bad == "track":
        data["zsmlYxs"][0]["exportZsmlYxZys"][0]["exportZsmlYxZyYjfxs"].pop(0)
    response = page(data)
    if bad == "redirect":
        response.final_url = "https://example.org/"
    if bad == "html":
        response.content_type = "text/html"
    if bad == "truncated":
        response.truncated = True
    if bad == "array":
        response.body = "[]"
    monkeypatch.setattr("gradwindow.monitor.fetch_page", lambda *a, **kw: response)
    result = check_university(
        {"homepageUrl": URL, "evidenceRecords": [record("01")]},
        {"contentHash": "known"},
        True,
    )
    assert result["status"] != "ok" and not result["changed"]
    assert result["contentHash"] == "known" and "evidenceByRecord" not in result


def test_no_json_request_outside_official_catalogue(monkeypatch):
    calls = []

    def fetch(url, **kwargs):
        calls.append(kwargs)
        return page(school())

    monkeypatch.setattr("gradwindow.monitor.fetch_page", fetch)
    for url in (
        URL.replace("https", "http"),
        URL.replace(".cn/", ".cn.example.org/"),
        URL.replace(".cn/", ".cn@example.org/"),
        URL.replace("zslx=1", "zslx=2"),
        URL + "&yxsdm=080",
    ):
        check_university({"homepageUrl": url}, None)
        assert "accept" not in calls[-1]


def test_cutoff_requires_the_reviewed_programme_round_and_dates():
    row = record("01")
    assert _official_cutoff(row) == "14:00+08:00"
    english = f"{row['scopeId']} | 2nd Round: 8:00 AM January 1, 2027-5:00 PM February 22, 2027(Beijing Time)"
    assert _official_cutoff({**row, "evidence": english}) == "17:00+08:00"
    assert _official_cutoff({**row, "evidence": english, "round": "Round 3"}) is None
    assert (
        _official_cutoff({**row, "evidence": english.replace("5:00 PM", "5:00")})
        is None
    )
    for change in (
        dict(round="Round 1"),
        dict(intake="Autumn 2026"),
        dict(scopeId=record("02")["scopeId"]),
        dict(sourceUrl=catalog_query_url("catalog-2027", "077")),
        dict(opensAt="2027-01-02"),
        dict(closesAt="2027-02-23"),
        dict(dataStatus="predicted"),
        dict(applicantCategories=["all"]),
        dict(evidence=row["evidence"].replace("14:00", "24:00")),
        dict(evidence=row["evidence"] + SCHEDULE),
    ):
        assert _official_cutoff({**row, **change}) is None
