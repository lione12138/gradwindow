from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

from gradwindow.io import read_json

ROOT = Path(__file__).parents[1]


def test_frontend_localizes_chinese_record_labels() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend localization tests"
    module_uri = (
        (Path(__file__).parents[1] / "web" / "localization.js").resolve().as_uri()
    )
    script = f"""
      import {{
        countryLabel,
        programmeLabel,
        programmeSearchTerms,
        regionLabel,
        roundLabel,
        schoolLabels,
        setProgrammeTranslations,
      }} from {json.dumps(module_uri)};
      setProgrammeTranslations({{
        translations: {{
          "new-ai-programme": {{
            zh: "人工智能硕士项目",
            aliasesZh: ["AI 硕士"],
          }},
          "ucl-advanced-materials-science-msc": {{
            zh: "高级材料科学硕士项目",
          }},
          "mit-aeronautics-and-astronautics-masters": {{
            zh: "航空航天硕士项目",
          }},
        }},
      }});
      console.log(JSON.stringify({{
        country: countryLabel("United Kingdom", "zh"),
        countryUs: countryLabel("United States", "zh"),
        countryHk: countryLabel("Hong Kong SAR", "zh"),
        countryEe: countryLabel("Estonia", "zh"),
        countryLv: countryLabel("Latvia", "zh"),
        countryMo: countryLabel("Macao", "zh"),
        region: regionLabel("Europe", "zh"),
        school: schoolLabels({{
          school: "UCL (University College London)",
          schoolZh: "伦敦大学学院",
        }}, "zh"),
        programme: programmeLabel(
          "ucl-advanced-materials-science-msc",
          "Advanced Materials Science MSc",
          "zh",
        ),
        searchTerms: programmeSearchTerms(
          "new-ai-programme",
          "Artificial Intelligence MSc",
        ),
        round: roundLabel("Visa applicants", "zh"),
        mitProgramme: programmeLabel(
          "mit-aeronautics-and-astronautics-masters",
          "Aeronautics and Astronautics",
          "zh",
        ),
        mitRound: roundLabel("Round 1", "zh"),
        admissions: ["Guaranteed review deadline", "MoveIN pre-selection only",
          "Business Analytics / Digital Management - Round 3"].map(value => roundLabel(value, "zh")),
      }}));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout) == {
        "country": "英国",
        "countryUs": "美国",
        "countryHk": "中国香港",
        "countryEe": "爱沙尼亚",
        "countryLv": "拉脱维亚",
        "countryMo": "中国澳门",
        "region": "欧洲",
        "school": {
            "primary": "伦敦大学学院",
            "secondary": "",
        },
        "programme": "高级材料科学硕士项目",
        "searchTerms": [
            "Artificial Intelligence MSc",
            "人工智能硕士项目",
            "AI 硕士",
            "new-ai-programme",
        ],
        "round": "需要学生签证申请人",
        "mitProgramme": "航空航天硕士项目",
        "mitRound": "第一轮",
        "admissions": [
            "保证审理截止日",
            "仅限 MoveIN 预选申请",
            "商业分析与数字管理方向第 3 轮",
        ],
    }


def test_frontend_english_mode_does_not_show_chinese_school_alias() -> None:
    node = shutil.which("node")
    assert node is not None, "Node.js is required for frontend localization tests"
    module_uri = (
        (Path(__file__).parents[1] / "web" / "localization.js").resolve().as_uri()
    )
    script = f"""
      import {{ schoolLabels }} from {json.dumps(module_uri)};
      console.log(JSON.stringify(schoolLabels({{
        school: "UCL (University College London)",
        schoolZh: "伦敦大学学院",
      }}, "en")));
    """
    result = subprocess.run(
        [node, "--input-type=module", "-e", script],
        check=True,
        capture_output=True,
        text=True,
    )
    assert json.loads(result.stdout) == {
        "primary": "UCL (University College London)",
        "secondary": "",
    }


def test_every_published_scope_has_a_chinese_translation() -> None:
    applications = read_json(ROOT / "data" / "applications.json")["applications"]
    predictions = read_json(ROOT / "data" / "predictions.json")["predictions"]
    recurring_windows = read_json(ROOT / "data" / "recurring-windows.json")[
        "recurringWindows"
    ]
    translations = read_json(ROOT / "data" / "programme-translations.json")[
        "translations"
    ]
    displayed_scope_ids = {
        record["scopeId"]
        for record in [*applications, *predictions, *recurring_windows]
    }
    displayed_scope_ids.update(
        item["programmeId"]
        for item in read_json(ROOT / "data" / "reviewed-deadlines.json")["deadlines"]
    )
    guidance = read_json(ROOT / "data" / "programme-guidance.json")
    displayed_scope_ids.update(
        pid for policy in guidance["policies"] for pid in policy["programmeIds"]
    )
    displayed_scope_ids.update(
        rule["programmeId"]
        for rule in guidance.get("courseRules", [])
        if {"guidance", "exception"}.intersection(rule["decisions"].values())
    )
    missing = sorted(displayed_scope_ids - translations.keys())
    empty = sorted(
        scope_id
        for scope_id in displayed_scope_ids.intersection(translations)
        if not str(translations[scope_id].get("zh", "")).strip()
    )
    non_chinese = sorted(
        scope_id
        for scope_id in displayed_scope_ids.intersection(translations)
        if not re.search(r"[\u3400-\u9fff]", translations[scope_id].get("zh", ""))
    )

    assert not missing, f"Missing Chinese programme translations: {missing[:20]}"
    assert not empty, f"Empty Chinese programme translations: {empty[:20]}"
    assert not non_chinese, (
        f"Programme translations without Chinese text: {non_chinese[:20]}"
    )
