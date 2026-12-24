import json
import subprocess
from datetime import date

import pytest

from gradwindow.io import read_json, write_json
from gradwindow.paths import ROOT
from gradwindow.programme_guidance import GUIDANCE_PATH, load_programme_guidance


def test_guidance_is_scoped_not_inherited_by_other_courses_or_windows():
    guidance = load_programme_guidance(today=date(2026, 12, 23))
    cs = guidance["jhu-engineering-professionals-computer-science-ms"]
    assert cs["kind"] == "rolling-year-round"
    assert "jhu-497-computer-science-master-science-engineering" not in guidance
    assert not any({"opensAt", "closesAt"} & item.keys() for item in guidance.values())
    assert guidance["harvard-middle-eastern-studies-am"]["kind"] == "month-only"
    pid = "oxford-social-data-science-msc-full-time"
    assert guidance[pid]["kind"] == "open-confirmed"
    assert pid not in load_programme_guidance(today=date(2026, 12, 30))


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


def test_conflicting_sources_are_temporary_and_never_create_a_date():
    pid = "gatech-architecture-march-atlanta-master"
    notice = load_programme_guidance(today=date(2026, 12, 24))[pid]
    assert notice["kind"] == "conflicting-sources"
    assert notice["portalUrl"].startswith("https://gradapp.gatech.edu/")
    assert notice["sourceUrl"].startswith("https://arch.gatech.edu/")
    assert not {"opensAt", "closesAt", "excerpt", "portalExcerpt"} & notice.keys()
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
