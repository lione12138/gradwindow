from __future__ import annotations

import json
import re
from datetime import date
from html import escape
from pathlib import Path
from typing import Annotated, Literal

from pydantic import AnyHttpUrl, Field, StringConstraints

from .discovery import same_official_domain
from .io import read_json
from .models import DataModel
from .paths import ROOT, UNIVERSITIES_PATH

MEDICAL_PATH = ROOT / "data" / "medical-schools.json"
# Stony Brook's medical school operates on a separate domain.
FACULTY_DOMAINS = {"stony-brook-university": ["renaissance.stonybrookmedicine.edu"]}
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


class MedicalProgramme(DataModel):
    name: Text
    name_zh: Text = Field(alias="nameZh")
    route: Literal["direct", "graduate"]
    url: AnyHttpUrl
    eligibility_url: AnyHttpUrl = Field(alias="eligibilityUrl")
    note: Text
    note_zh: Text = Field(alias="noteZh")
    window_ids: list[Text] = Field(alias="windowIds")


class MedicalSchool(DataModel):
    university_id: Text = Field(alias="universityId")
    name: Text
    name_zh: Text = Field(alias="nameZh")
    url: AnyHttpUrl
    programmes: list[MedicalProgramme] = Field(min_length=1)


class MedicalDirectory(DataModel):
    verified_at: date = Field(alias="verifiedAt")
    schools: list[MedicalSchool] = Field(min_length=1)


def load_medical_schools(
    undergraduate_windows: list[dict], path: Path = MEDICAL_PATH
) -> dict:
    """Resolve only explicitly reviewed links to existing undergraduate windows."""
    directory = MedicalDirectory.model_validate(read_json(path))
    if directory.verified_at > date.today():
        raise ValueError("Medical directory verification date is in the future")
    universities = {s["id"]: s for s in read_json(UNIVERSITIES_PATH)["universities"]}
    windows = {w["id"]: w for w in undergraduate_windows}
    seen_schools: set[str] = set()
    linked: set[str] = set()
    data = directory.model_dump(mode="json", by_alias=True)
    for school in data["schools"]:
        uid = school["universityId"]
        if uid not in universities or uid in seen_schools:
            raise ValueError(f"{uid}: unknown or duplicate medical school")
        seen_schools.add(uid)
        university = universities[uid]
        for key in ("school", "schoolZh", "country"):
            school[key] = university.get(key) or university["school"]
        if school["country"] == "China":
            school["country"] = "China (Mainland)"
        domains = [*university["officialDomains"], *FACULTY_DOMAINS.get(uid, [])]
        seen_programmes: set[tuple[str, str]] = set()
        for programme in school["programmes"]:
            key_pair = (programme["route"], programme["name"].casefold())
            if key_pair in seen_programmes:
                raise ValueError(f"{uid}: duplicate medical programme")
            seen_programmes.add(key_pair)
            urls = [school["url"], programme["url"], programme["eligibilityUrl"]]
            if not all(same_official_domain(url, domains) for url in urls):
                raise ValueError(f"{uid}: expected official medical school links")
            programme["windows"] = []
            for window_id in programme.pop("windowIds"):
                window = windows.get(window_id)
                # Reject broad admissions rounds (including ones excluding medicine).
                if (
                    not window
                    or window_id in linked
                    or window["universityId"] != uid
                    or programme["route"] != "direct"
                    or not re.match(
                        r"^(?:(?:Direct-entry |Clinical |Human |BMBS )?Medicine\b"
                        r"|Sydney BMed/MD via UAC\b|Health Science Center – Clinical Medicine\b"
                        r"|Bachelor of Medicine and the Bachelor of Surgery\b)",
                        window["scope"],
                    )
                ):
                    raise ValueError(f"{uid}: invalid medical window {window_id}")
                linked.add(window_id)
                programme["windows"].append(
                    {
                        key: window[key]
                        for key in (
                            "id",
                            "scope",
                            "scopeZh",
                            "intake",
                            "intakeZh",
                            "round",
                            "opensAt",
                            "closesAt",
                            "sourceUrl",
                            "openingSourceUrl",
                            "applicationUrl",
                            "applicantScope",
                            "verifiedAt",
                        )
                    }
                )
    return data


def render_medical_schools(directory: dict) -> str:
    """Provide usable programme and evidence links even without JavaScript."""
    payload = json.dumps(directory, ensure_ascii=False, separators=(",", ":"))
    payload = payload.replace("<", "\\u003c")
    parts = [f'<script type="application/json" id="medical-data">{payload}</script>']
    for school in directory["schools"]:
        parts.append(
            f'<article class="medical-school"><h2><a href="{escape(school["url"])}">'
            f"{escape(school['name'])}</a></h2><ul>"
        )
        for item in school["programmes"]:
            parts.append(
                f'<li><a href="{escape(item["url"])}">{escape(item["name"])}</a> '
                f"{escape(item['note'])} "
                f'<a href="{escape(item["eligibilityUrl"])}">Entry requirements</a>'
            )
            for window in item["windows"]:
                parts.append(
                    f"<p>{escape(window['scope'])} · {escape(window['intake'])} · "
                    f"{escape(window['round'].replace('-', ' '))} · "
                    f'<a href="{escape(window["openingSourceUrl"])}">{window["opensAt"]}</a> – '
                    f'<a href="{escape(window["sourceUrl"])}">{window["closesAt"]}</a></p>'
                )
            parts.append("</li>")
        parts.append("</ul></article>")
    return "\n".join(parts)
