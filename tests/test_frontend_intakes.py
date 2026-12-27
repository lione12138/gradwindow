from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

from gradwindow.intakes import parse_intake_details


def test_frontend_groups_equivalent_fall_intakes() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend intake tests"
    module_uri = (
        (Path(__file__).parents[1] / "web" / "intake-filter.js").resolve().as_uri()
    )
    script = f"""
      import {{ canonicalIntake, deadlineIntakeLabel, intakeLabel }} from {json.dumps(module_uri)};
      const examples = [
        {{ intakeDetails: {{ cycleYear: 2026, term: "fall", startMonth: 9 }} }},
        {{ intakeDetails: {{ cycleYear: 2026, term: "fall", startMonth: 8 }} }},
        {{ intakeDetails: {{ cycleYear: 2026, term: "michaelmas", startMonth: 10 }} }},
        {{ intakeDetails: {{ cycleYear: 2026, term: "other", startMonth: 8 }} }},
      ].map(canonicalIntake);
      const academic = canonicalIntake({{
        intake: "Academic Year 2028",
        intakeDetails: {{
          cycleYear: 2028,
          term: "other",
          startMonth: null,
          academicYearEnd: null
        }}
      }});
      console.log(JSON.stringify({{
        keys: examples.map((item) => item.key),
        en: intakeLabel(examples[0], "en"),
        zh: intakeLabel(examples[0], "zh"),
        academicKey: academic.key,
        academicLabel: intakeLabel(academic, "en"),
        deadlines: ["Spring 2028", "January 2028", "Special entry 2028", "Semester 1 2028", "Semester 2 2028",
                    "Term 3 2028", "Quarter Two 2028", "Quarter Four 2028"].map(intake =>
          deadlineIntakeLabel({{ intake, intakeDetails: {{cycleYear:2028, term:"spring",startMonth:1}} }}, "zh")),
      }}));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout) == {
        "keys": ["fall:2026"] * 4,
        "en": "Fall 2026",
        "zh": "2026 秋季",
        "academicKey": "academic:2028",
        "academicLabel": "Academic Year 2028",
        "deadlines": [
            "2028 春季",
            "2028 年 1 月",
            "Special entry 2028",
            "2028 第一学期",
            "2028 第二学期",
            "2028 年第 3 学期",
            "2028 年第 2 季度",
            "2028 年第 4 季度",
        ],
    }


def test_deadline_labels_preserve_explicit_period_and_academic_year() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend intake tests"
    module_uri = (
        (Path(__file__).parents[1] / "web" / "intake-filter.js").resolve().as_uri()
    )
    translations = {
        "Winter semester 2027/28": "2027/28 冬季学期",
        "Winter 2027": "2027 冬季",
        "Semester I 2027-28": "2027/28 第一学期",
        "Semester II 2027/2028": "2027/28 第二学期",
        "2027/28": "2027/28 学年",
        "2027 entry": "2027 年入学",
        "Entry 2027": "2027 年入学",
        "February 2027": "2027 年 2 月",
        "June 2027": "2027 年 6 月",
        "October 2027": "2027 年 10 月",
        "Session 1 2027": "2027 年第 1 学期",
        "Trimester 2 2027": "2027 年第 2 学期（三学期制）",
        "Term 4 2027": "2027 年第 4 学期",
        "Spring Session 2027": "2027 春季",
        "Autumn Session 2027": "2027 秋季",
        "Special entry 2027": "Special entry 2027",
    }
    records = [
        {"intake": label, "intakeDetails": parse_intake_details(label)}
        for label in translations
    ]
    script = f"""
      import {{ canonicalIntake, deadlineIntakeLabel, intakeLabel }} from {json.dumps(module_uri)};
      const records = {json.dumps(records)};
      const winter = canonicalIntake(records[0]);
      console.log(JSON.stringify({{
        deadlines: records.map(r => [deadlineIntakeLabel(r, "en"), deadlineIntakeLabel(r, "zh")]),
        winter: ["en", "zh"].map(lang => intakeLabel(winter, lang)),
        same: winter.key === canonicalIntake(records[1]).key,
      }}));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    data = json.loads(result.stdout)
    assert dict(data["deadlines"]) == translations
    assert data["winter"] == ["Winter semester 2027/28", "2027/28 冬季学期"]
    assert not data["same"]


def test_full_windows_keep_explicit_months_without_changing_season_filters() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend intake tests"
    web = (Path(__file__).parents[1] / "web").resolve()
    intakes = {
        "August 2027": ["August 2027", "2027 年 8 月"],
        "September 2027": ["September 2027", "2027 年 9 月"],
        "October 2027": ["October 2027", "2027 年 10 月"],
        "Autumn 2027": ["Fall 2027", "2027 秋季"],
        "February 2027": ["February 2027", "2027 年 2 月"],
        "April 2027": ["April 2027", "2027 年 4 月"],
        "June 2027": ["June 2027", "2027 年 6 月"],
        "Summer 2027": ["Summer 2027", "2027 夏季"],
        "Spring (March) 2027": ["Spring (March) 2027", "2027 春季（3 月）"],
        "February 2027 (Term 1)": [
            "February 2027 (Term 1)",
            "2027 年 2 月（第 1 学期）",
        ],
        "2027/28": ["Academic Year 2027/28", "2027/28 学年"],
        "Winter semester 2027/28": ["Winter semester 2027/28", "2027/28 冬季学期"],
    }
    rows = [
        {"intake": label, "intakeDetails": parse_intake_details(label)}
        for label in intakes
    ]
    script = f"""
      import {{ canonicalIntake, windowIntakeLabel }} from {json.dumps((web / "intake-filter.js").as_uri())};
      import {{ groupEquivalentWindows }} from {json.dumps((web / "window-grouping.js").as_uri())};
      const rows = {json.dumps(rows)}.map(row => ({{
        ...row, scopeType: "programme", universityId: "ntu",
        opensAt: "2026-12-01", closesAt: "2027-01-28",
      }}));
      const groups = groupEquivalentWindows([...rows, {{ ...rows[1] }}]);
      console.log(JSON.stringify({{
        display: rows.map(row => ["en","zh"].map(lang => windowIntakeLabel(row, lang))),
        filters: rows.slice(0,4).map(row => canonicalIntake(row).key),
        groups: groups.map(group => group.records.map(r => r.intake)),
      }}));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        encoding="utf-8",
    )
    rendered = json.loads(result.stdout)
    assert rendered["display"] == list(intakes.values())
    assert rendered["filters"] == ["fall:2027"] * 4
    assert rendered["groups"] == [
        [label, label] if label == "September 2027" else [label] for label in intakes
    ]
