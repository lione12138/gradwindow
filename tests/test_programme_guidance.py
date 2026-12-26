import json
import subprocess
from datetime import date, timedelta

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.paths import ROOT
from gradwindow.programme_guidance import GUIDANCE_PATH, load_programme_guidance


def test_unavailable_intake_is_scoped_and_expires(tmp_path):
    item = next(
        x
        for x in read_json(GUIDANCE_PATH)["policies"]
        if x["kind"] == "intake-unavailable"
    )
    path = tmp_path / "guidance.json"
    (pid,) = item["programmeIds"]
    expires = date.fromisoformat(item["reviewThrough"])
    write_json(path, {"policies": [item]})
    assert (
        load_programme_guidance(path, today=expires)[pid]["kind"]
        == "intake-unavailable"
    )
    assert not load_programme_guidance(path, today=expires + timedelta(days=1))
    for change in (
        {"programmeIds": [pid, pid]},
        {"intake": "all"},
        {"reviewThrough": "2099-01-01"},
    ):
        write_json(path, {"policies": [item | change]})
        with pytest.raises(ValueError):
            load_programme_guidance(path)


def _checked_policy(pid):
    return next(
        item
        for item in read_json(GUIDANCE_PATH)["policies"]
        if item["programmeIds"] == [pid]
    )


def test_open_round_is_bound_to_the_reviewed_record_and_does_not_leak_watch_metadata(
    tmp_path,
):
    pid = "imperial-finance-msc"
    policy = _checked_policy(pid)
    path = tmp_path / "policies.json"
    checked = date.fromisoformat(policy["verifiedAt"])
    write_json(path, {"policies": [policy]})
    notice = load_programme_guidance(path, today=checked)[pid]
    assert notice["deadlineId"] == policy["deadlineId"]
    assert "watchExcerpts" not in notice and "opensAt" not in notice
    for change in (
        {"deadlineId": "unknown-deadline"},
        {"intake": "September 2027"},
        {"kind": "eligibility"},
        {"excerpt": "Different admission cycle"},
    ):
        write_json(path, {"policies": [policy | change]})
        with pytest.raises(ValueError, match="must match"):
            load_programme_guidance(path, today=checked)


def test_guidance_is_scoped_not_inherited_by_other_courses_or_windows():
    guidance = load_programme_guidance(today=date(2026, 12, 23))
    cs = guidance["jhu-engineering-professionals-computer-science-ms"]
    assert cs["kind"] == "rolling-year-round"
    assert "jhu-497-computer-science-master-science-engineering" not in guidance
    assert not any({"opensAt", "closesAt"} & item.keys() for item in guidance.values())
    assert guidance["harvard-middle-eastern-studies-am"]["kind"] == "month-only"


@pytest.mark.parametrize(
    "pid",
    [
        "oxford-advanced-computer-science-msc-full-time",
        "oxford-mathematical-sciences-msc-full-time",
        "oxford-social-data-science-msc-full-time",
    ],
)
def test_open_notices_apply_only_during_the_review_period(pid):
    policy = _checked_policy(pid)
    checked = date.fromisoformat(policy["verifiedAt"])
    expires = date.fromisoformat(policy["reviewThrough"])
    assert checked <= expires <= checked + timedelta(days=7)
    assert pid not in load_programme_guidance(today=checked - timedelta(days=1))
    notice = load_programme_guidance(today=checked)[pid]
    assert notice["kind"] == "open-confirmed"
    assert not {"opensAt", "closesAt"} & notice.keys()
    assert load_programme_guidance(today=expires)[pid] == notice
    assert pid not in load_programme_guidance(today=expires + timedelta(days=1))


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("sourceUrl", "https://example.com"),
        ("reviewThrough", "2027-12-31"),
        ("verifiedAt", "2099-01-01"),
        ("opensAt", "2026-09-01"),
        ("programmeIds", ["cmu-computer-science-ms"]),
        ("programmeIds", ["missing"]),
    ],
)
def test_guidance_rejects_unsupported_claims(tmp_path, field, value):
    item = next(
        r for r in read_json(GUIDANCE_PATH)["policies"] if r["kind"] == "open-confirmed"
    )
    item[field] = value
    path = tmp_path / "guidance.json"
    write_json(path, {"policies": [item]})
    with pytest.raises(ValueError):
        load_programme_guidance(path, today=date(2026, 12, 23))


@pytest.mark.parametrize(
    "pid",
    ["gatech-architecture-march-atlanta-master", "gatech-architecture-atlanta-master"],
)
def test_conflicting_sources_are_temporary_and_never_create_a_date(pid):
    policy = _checked_policy(pid)
    notice = load_programme_guidance(today=date.fromisoformat(policy["verifiedAt"]))[
        pid
    ]
    assert notice["kind"] == "conflicting-sources"
    assert notice["portalUrl"].startswith("https://gradapp.gatech.edu/")
    assert notice["sourceUrl"].startswith("https://arch.gatech.edu/")
    assert not {"opensAt", "closesAt", "excerpt", "portalExcerpt"} & notice.keys()
    expires = date.fromisoformat(policy["reviewThrough"])
    assert expires < date(2026, 12, 31)
    assert pid not in load_programme_guidance(today=expires + timedelta(days=1))
    assert pid not in load_programme_guidance(today=date(2026, 12, 31))


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("portalUrl", "https://example.org/"),
        ("portalUrl", "https://gradapp.gatech.edu/another-degree"),
        ("portalExcerpt", None),
        ("reviewThrough", "2027-01-03"),
    ],
)
def test_conflict_requires_both_sources_for_the_same_programme(tmp_path, key, value):
    item = next(
        r
        for r in read_json(GUIDANCE_PATH)["policies"]
        if r["kind"] == "conflicting-sources"
    )
    path = tmp_path / "guidance.json"
    write_json(path, {"policies": [{**item, key: value}]})
    with pytest.raises(ValueError):
        load_programme_guidance(path, today=date(2026, 12, 24))


def test_cached_guidance_expires_without_a_rebuild():
    script = """
      import {decodeProgrammeIndex} from "./web/frontend-data.js";
      const payload = {
        version: 1, rows: [["p", 0, "Programme", 0, 0, 0, 0]],
        schools: ["u"], degrees: ["MS"], faculties: ["Engineering"], urls: ["https://a.edu"],
        guidance: { p: {kind: "open-confirmed", verifiedAt: "2027-01-01", reviewThrough: "2027-01-07"} }
      };
      console.log(JSON.stringify(["2026-12-31","2027-01-01","2027-01-07","2027-01-08"]
        .map(date => Boolean(decodeProgrammeIndex(payload, date)[0].guidance))));
    """
    output = subprocess.check_output(
        ["node", "--input-type=module", "-e", script], cwd=ROOT, text=True
    )
    assert json.loads(output) == [False, True, True, False]
