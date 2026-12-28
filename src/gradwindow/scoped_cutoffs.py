"""Expose a clock only for the precise round and evidence reviewed together."""

from typing import NamedTuple

from .reviewed_observations import (
    JOINT_ADMISSIONS,
    REVIEWED_INTAKES,
    observation_fingerprint,
)

_KYOTO = "kyoto-university"
_AALTO = "aalto-university"
_DELHI = "indian-institute-of-technology-delhi-iitd"
_ZURICH = "university-of-zurich-uzh"
_KCL = "king-s-college-london-kcl"
_UNC = "university-of-north-carolina-chapel-hill"
_DELHI_MTECH = "iitd-abu-dhabi-energy-transition-sustainability-mtech"

_SOURCES = {
    _KYOTO: "https://www.ges.kyoto-u.ac.jp/ges/wp-content/uploads/2026/11/Guideline_EN_Master_R9_2.pdf",
    _AALTO: "https://www.aalto.fi/en/study-options/sustainable-urban-mobility-transitions-eit-master-of-science-technology",
    _DELHI: "https://admissions.abudhabi.iitd.ac.in/application/mtech",
    _ZURICH: "https://www.msfinance.uzh.ch/en/admission/applicationinformation.html",
}
_EXCERPTS = {
    _KYOTO: [
        "Guideline for International Applicants … ENROLLMENT DATE April 1, 2027 … "
        "Application period from January 7 to 3 pm on January 15, 2027 (JST)"
    ],
    _AALTO: [
        "16 November 2026 09.00/9 am (UTC+2) … 1 February 2027 13.00/1 pm (UTC+2)",
        "1 February 2027 13.00/1 pm (UTC+2) … 15 April 2027 15.00/3 pm (UTC+3)",
    ],
    _DELHI: [
        "M. Tech. Admissions - Semester I, 2027-28",
        "Last date for submission of online application (Round 1): February 03, 2027 (05:00 pm)",
        "Last date for submission of online application (Round 2): March 31, 2027 (05:00 pm)",
        "All times are in Gulf Standard Time (GMT+4:00)",
    ],
    _ZURICH: [
        "Applications for a start in fall semester 2027 will be open from "
        "15 November 2026 to 15 January 2027 (23:59 CET)."
    ],
}


# The full window uses the cycle-specific portal and bulletin together.
# The older deadline-only review still uses the general two-round schedule.
_DELHI_SCHEDULE = [
    {
        "sourceUrl": _SOURCES[_DELHI] + "-sem-1-2027-28",
        "excerpt": " … ".join(
            [
                _EXCERPTS[_DELHI][0],
                _EXCERPTS[_DELHI][1],
                _EXCERPTS[_DELHI][3],
                "Who can Apply UAE Nationals International (including Indian, and Indian Expatriates)",
            ]
        ),
    },
    {
        "sourceUrl": "https://admissions.abudhabi.iitd.ac.in/uploads/application-setting/15/"
        "mtech-sem-1-2027-28_information-bulletin_SVmV4FJK.pdf",
        "excerpt": "M. TECH. ADMISSIONS ENERGY TRANSITION & SUSTAINABILITY … "
        "DECEMBER 2026 16TH Opening of the admission portal … "
        "3RD Last date of receiving applications (Round 1)",
    },
]


_PRIMARY = {
    uid: [{"sourceUrl": _SOURCES[uid], "excerpt": text} for text in texts]
    for uid, texts in _EXCERPTS.items()
}
_SCHEDULES = {
    _KYOTO: _PRIMARY[_KYOTO],
    _AALTO: _PRIMARY[_AALTO],
    _DELHI: _DELHI_SCHEDULE,
}


class _ProgrammeClock(NamedTuple):
    excerpt: str
    offset_time: str
    evidence_hash: str


# Pin the complete ordered evidence (including supplementary URLs) separately
# from the application's observation. KCL's second source also has a different
# deadline for Medicine and Dentistry. Only the standard UCAS clause applies.
_KCL_ADMISSIONS = "https://www.kcl.ac.uk/study/undergraduate/how-to-apply"
_KCL_NURSING = {
    "kcl-adult-nursing-registration-msc": (
        "nursing-with-registration-as-an-adult-nurse-msc",
        "e5725e7ce08d1d3c5e8a756ffd6b00356e5c768b68c7eec4e1f58b0032724461",
    ),
    "kcl-mental-health-nursing-registration-msc": (
        "nursing-with-registration-as-a-mental-health-nurse-msc",
        "9464aca6200cd63f8ec60ce8f4a5d87937c1dd0ea7ca623d09d4e1b1539f1638",
    ),
    "kcl-dual-nursing-registration-mnurs": (
        "master-of-nursing-dual-award-with-registration-as-an-adult-nurse-and-a-mental-health-nurse",
        "b1aadfdb9b2eb41b3070a472757120ff297b2afbebcaaebda62288d58ce71719",
    ),
}


_REVIEWED_CLOCKS = {
    key: (
        host.fingerprint,
        _ProgrammeClock(host.clock_excerpt, host.clock, host.evidence_hash),
    )
    for key, host in (JOINT_ADMISSIONS | REVIEWED_INTAKES).items()
    if host.clock_excerpt and host.clock
}
_REVIEWED_CLOCKS.update(
    {
        "ukm-nycu-microengineering-and-nanoelectronics-msc-fall-2027-dual-degree": (
            "f47032c0e287c1b509f19aab147b23fd9efb558f34692cc3f4a1f161fa7f6186",
            _ProgrammeClock(
                "Application Deadline: 11:59 AM Monday, March 15, 2027 (GMT+8 / TAIWAN time)",
                "11:59+08:00",
                "78202b1a656c4395f5cd2492690cdea76e558040ee0ee8e7c3b0e09e8e7e371c",
            ),
        ),
        "unc-education-school-administration-msa-2027-final-application-deadline": (
            "c4831780a281b54f4cc65edc5f4614d1ed1951652bcf12cd97c32b816fe76515",
            _ProgrammeClock(
                "The application closes at 11:59pm Eastern Time on the posted deadline date.",
                "23:59-05:00",
                "1f88795fcedb544a2548fd900e65f80545c078ca61e0b096d1279b455b2a8b5e",
            ),
        ),
    }
)


def _programme_clock(record: dict) -> _ProgrammeClock | None:
    if pinned := _REVIEWED_CLOCKS.get(record.get("id")):
        # Board records carry additional display fields. Compare only the
        # approved observation, including its intake and applicant scope.
        fields = (
            "id",
            "universityId",
            "scopeType",
            "scopeId",
            "round",
            "intake",
            "opensAt",
            "closesAt",
            "applicantCategories",
            "applicationUrl",
            "sourceUrl",
            "evidence",
            "intakeDetails",
            "entryPattern",
            "startDatePrecision",
        )
        raw = {key: record[key] for key in fields if key in record}
        fingerprint, clock = pinned
        if observation_fingerprint(raw) == fingerprint:
            return clock
        return None
    if record.get("scopeType") != "programme":
        return None
    if record.get("applicantCategories") != ["all"]:
        return None
    uid, pid = record.get("universityId"), record.get("scopeId")
    context = (
        record.get("intake"),
        record.get("round"),
        record.get("opensAt"),
        record.get("closesAt"),
    )
    if uid == _KCL and pid in _KCL_NURSING:
        slug, digest = _KCL_NURSING[pid]
        if (
            record.get("id") == f"{pid}-september-2027-all"
            and context
            == (
                "September 2027",
                "UCAS equal consideration",
                "2026-09-01",
                "2027-01-13",
            )
            and record.get("sourceUrl")
            == f"https://www.kcl.ac.uk/study/undergraduate/courses/{slug}/entry-requirements"
            and record.get("applicationUrl") == _KCL_ADMISSIONS
        ):
            return _ProgrammeClock(
                "The standard deadline for applications is 13 January 2027 18:00 (UK time)",
                "18:00+00:00",
                digest,
            )
    if (
        uid == _UNC
        and pid == "unc-education-school-counseling-m-e"
        and record.get("id") == f"{pid}-2027-application-deadline"
        and context
        == ("Summer 2027", "Application deadline", "2026-08-04", "2027-01-12")
        and record.get("sourceUrl")
        == "https://ed.unc.edu/academics/programs/school-counseling/how-to-apply-deadlines/"
        and record.get("applicationUrl") == "https://applynow.unc.edu/apply/"
    ):
        return _ProgrammeClock(
            "Application Deadline January 12, 2027 (11:59 PM ET)",
            "23:59-05:00",
            "bd3ad1868c211da6406c24038f204c6eb4cc1dbdbf0a8992248cb8db71d45f4f",
        )
    return None


def scoped_schedule(item: dict, proof: dict) -> str:
    """Check the whole schedule before selecting a specific round's excerpt."""
    uid = item.get("universityId")
    expected = _SCHEDULES.get(uid)
    clock = _programme_clock(item)
    if not expected and not clock:
        return ""
    if (
        proof.get("method") == "reviewed-schedule"
        and proof.get("reviewedBy")
        and proof.get("programmeId") == item.get("scopeId")
        and proof.get("universityId") == uid
        and proof.get("sourceUrl") == item.get("sourceUrl")
        and proof.get("observations", {}).get(item.get("id"))
        == observation_fingerprint(item)
    ):
        evidence = proof.get("evidence")
        if (
            clock
            and observation_fingerprint({"evidence": evidence}) == clock.evidence_hash
            and any(clock.excerpt in part["excerpt"] for part in evidence)
        ):
            return clock.excerpt
        if (
            expected
            and item.get("sourceUrl") == expected[0]["sourceUrl"]
            and evidence == expected
        ):
            index = 1 if uid == _AALTO and item.get("round") == "Round 2" else 0
            return expected[index]["excerpt"]
    return ""


def scoped_cutoff(record: dict) -> str | None:
    uid = record.get("universityId")
    official = record.get("dataStatus") == "official"
    if (
        record.get("trustStatus", "current") != "current"
        or record.get("deadlineSemantics", "on") != "on"
    ):
        return None
    if official and (uid in (_KCL, _UNC) or record.get("id") in _REVIEWED_CLOCKS):
        clock = _programme_clock(record)
        if (
            clock
            and record.get("evidence")
            and record.get("_reviewedSchedule") == clock.excerpt
        ):
            return clock.offset_time
        return None
    expected = (_SCHEDULES if official else _PRIMARY).get(uid)
    if not expected or record.get("sourceUrl") != expected[0]["sourceUrl"]:
        return None
    context = (
        record.get("intake"),
        record.get("round"),
        record.get("applicantCategories"),
        record.get("opensAt"),
        record.get("closesAt"),
    )
    if uid in (_DELHI, _ZURICH) and not official:
        if (
            record.get("dataStatus") != "deadline-only"
            or not record.get("reviewedBy")
            or record.get("evidence") != expected
        ):
            return None
        programme = record.get("programmeId")
        if (
            uid == _DELHI
            and programme == _DELHI_MTECH
            and context
            in (
                ("Semester I 2027-28", "Round 1", ["all"], None, "2027-02-03"),
                ("Semester I 2027-28", "Round 2", ["all"], None, "2027-03-31"),
            )
        ):
            return "17:00+04:00"
        if (
            uid == _ZURICH
            and programme == "uzh-quantitative-finance-specialized-master-master"
            and context
            == ("Fall 2027", "Programme pre-selection", ["all"], None, "2027-01-15")
        ):
            return "23:59+01:00"
        return None

    if (
        not official
        or record.get("scopeType") != "programme"
        or not record.get("evidence")
    ):
        return None
    excerpt = record.get("_reviewedSchedule")
    if (
        uid == _DELHI
        and record.get("scopeId") == _DELHI_MTECH
        and context
        == ("Semester I 2027-28", "Round 1", ["all"], "2026-12-16", "2027-02-03")
        and excerpt == _DELHI_SCHEDULE[0]["excerpt"]
    ):
        return "17:00+04:00"
    if (
        uid == _KYOTO
        and record.get("scopeId") == "kyoto-environmental-management-general-master"
        and context
        == (
            "April 2027",
            "General application deadline",
            ["international-students"],
            "2027-01-07",
            "2027-01-15",
        )
        and excerpt == _EXCERPTS[uid][0]
    ):
        return "15:00+09:00"
    if (
        uid == _AALTO
        and record.get("scopeId")
        == "aalto-sustainable-urban-mobility-transitions-eit-msc"
    ):
        if (
            context
            == (
                "Autumn 2027",
                "Round 1",
                ["eit-mobility-first"],
                "2026-11-16",
                "2027-02-01",
            )
            and excerpt == _EXCERPTS[uid][0]
        ):
            return "13:00+02:00"
        if (
            context
            == (
                "Autumn 2027",
                "Round 2",
                ["eit-mobility-second"],
                "2027-02-01",
                "2027-04-15",
            )
            and excerpt == _EXCERPTS[uid][1]
        ):
            return "15:00+03:00"
    return None
