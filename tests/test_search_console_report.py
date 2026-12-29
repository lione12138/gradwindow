from __future__ import annotations

import importlib.util
import json
from datetime import date, timedelta
from pathlib import Path

import httpx
import pytest

_SCRIPT = Path(__file__).parents[1] / "scripts" / "search_console_report.py"
_SPEC = importlib.util.spec_from_file_location("search_console_report", _SCRIPT)
assert _SPEC and _SPEC.loader
gsc = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(gsc)


def daily(start, count):
    return [{"keys": [(start + timedelta(days=i)).isoformat()]} for i in range(count)]


@pytest.fixture
def mock_api(monkeypatch):
    monkeypatch.setenv("GSC_ACCESS_TOKEN", "example-secret")
    client = httpx.Client

    def install(handle):
        monkeypatch.setattr(
            gsc.httpx,
            "Client",
            lambda **kwargs: client(transport=httpx.MockTransport(handle), **kwargs),
        )

    return install


@pytest.mark.parametrize(("days", "exit_code"), [(28, 0), (3, 1), (0, 1)])
def test_totals_and_top_rows_for_sparse_or_full_periods(
    mock_api, capsys, days, exit_code
):
    requests = []
    total = {"clicks": 42, "impressions": 420, "ctr": 0.1, "position": 9.25}

    def handle(request):
        assert request.method == "POST"
        assert request.headers["authorization"] == "Bearer example-secret"
        assert request.url.raw_path == (
            b"/webmasters/v3/sites/https%3A%2F%2Fgradwindow.com%2F/searchAnalytics/query"
        )
        body = json.loads(request.content)
        requests.append(body)
        assert body["dataState"] == "final" and body["type"] == "web"
        dim = body["dimensions"]
        if dim == ["date"]:
            rows = daily(date.fromisoformat(body["startDate"]), days)
        elif dim:
            assert body["rowLimit"] == 3
            value = "https://gradwindow.com/" if dim == ["page"] else "master deadlines"
            rows = [{**total, "clicks": 4, "keys": [value]}]
        else:
            assert body["aggregationType"] == "byProperty"
            rows = [{**total, "ignored": "extra-data"}]
        return httpx.Response(200, json={"rows": rows})

    mock_api(handle)
    args = ["--site", "https://gradwindow.com/", "--limit", "3"]
    code = gsc.main([*args, "--start", "2020-12-01", "--start", "2020-12-30"])
    assert code == exit_code
    out = capsys.readouterr().out
    assert "example-secret" not in out and "extra-data" not in out
    first, second = json.loads(out)["periods"]
    assert first["endDate"] == "2020-12-28" and second["endDate"] == "2021-01-26"
    assert first["propertyTotals"] == total
    assert first["topQueries"][0]["query"] == "master deadlines"
    assert first["topPages"][0]["page"] == "https://gradwindow.com/"
    if days < 28:
        assert first["status"] == "missing_daily_rows"
        assert len(first["missingDates"]) == 28 - days
        assert first["missingDates"][-1] == "2020-12-28"
    assert len(requests) == 8


def test_future_dates_never_query_or_report_traffic():
    today = date(2026, 12, 29)
    transport = httpx.MockTransport(lambda request: pytest.fail("Unexpected query"))
    with httpx.Client(transport=transport) as client:
        for day in (date(2026, 12, 2), date(2026, 12, 30)):
            pending = gsc.report_period(client, gsc.PROPERTIES[0], day, today, 1)
            assert pending["status"] == "period_not_finished"
            assert "propertyTotals" not in pending


def test_empty_report_signals_incomplete_coverage(mock_api, capsys):
    mock_api(lambda request: httpx.Response(200, json={}))
    assert gsc.main(["--start", "2020-12-01"]) == 1
    period = json.loads(capsys.readouterr().out)["periods"][0]
    assert period["status"] == "no_data"
    assert "propertyTotals" not in period
    assert len(period["missingDates"]) == 28


@pytest.mark.parametrize("status", [200, 401, 403, 429])
def test_errors_do_not_print_credentials(mock_api, capsys, status):
    def handle(request):
        return httpx.Response(status, text="example-secret")

    mock_api(handle)
    with pytest.raises(SystemExit) as error:
        gsc.main(["--start", "2020-12-01"])
    assert error.value.code == 2
    output = capsys.readouterr()
    assert not output.out and "example-secret" not in output.err


def test_requires_access_token(monkeypatch, capsys):
    monkeypatch.delenv("GSC_ACCESS_TOKEN", raising=False)
    with pytest.raises(SystemExit) as error:
        gsc.main(["--start", "2020-12-01"])
    assert error.value.code == 2
    assert "GSC_ACCESS_TOKEN" in capsys.readouterr().err
