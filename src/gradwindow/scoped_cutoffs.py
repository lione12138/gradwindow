"""Expose a clock only for the precise round and evidence reviewed together."""

from .window_reviews import observation_fingerprint

_KYOTO = "kyoto-university"
_AALTO = "aalto-university"
_DELHI = "indian-institute-of-technology-delhi-iitd"
_ZURICH = "university-of-zurich-uzh"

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


def _matches_evidence(row: dict, uid: str) -> bool:
    return row.get("evidence") == [
        {"sourceUrl": _SOURCES[uid], "excerpt": text} for text in _EXCERPTS[uid]
    ]


def scoped_schedule(item: dict, proof: dict) -> str:
    """Check the whole schedule before selecting a specific round's excerpt."""
    uid = item.get("universityId")
    if (
        uid in (_KYOTO, _AALTO)
        and proof.get("method") == "reviewed-schedule"
        and proof.get("programmeId") == item.get("scopeId")
        and proof.get("universityId") == uid
        and proof.get("sourceUrl") == item.get("sourceUrl") == _SOURCES[uid]
        and proof.get("observations", {}).get(item.get("id"))
        == observation_fingerprint(item)
        and _matches_evidence(proof, uid)
    ):
        index = 1 if uid == _AALTO and item.get("round") == "Round 2" else 0
        return _EXCERPTS[uid][index]
    return ""


def scoped_cutoff(record: dict) -> str | None:
    uid = record.get("universityId")
    if (
        uid not in _SOURCES
        or record.get("sourceUrl") != _SOURCES[uid]
        or record.get("trustStatus", "current") != "current"
        or record.get("deadlineSemantics", "on") != "on"
    ):
        return None
    context = (
        record.get("intake"),
        record.get("round"),
        record.get("applicantCategories"),
        record.get("opensAt"),
        record.get("closesAt"),
    )
    if uid in (_DELHI, _ZURICH):
        if (
            record.get("dataStatus") != "deadline-only"
            or not record.get("reviewedBy")
            or not _matches_evidence(record, uid)
        ):
            return None
        programme = record.get("programmeId")
        if (
            uid == _DELHI
            and programme == "iitd-abu-dhabi-energy-transition-sustainability-mtech"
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
        record.get("dataStatus") != "official"
        or record.get("scopeType") != "programme"
        or not record.get("evidence")
    ):
        return None
    excerpt = record.get("_reviewedSchedule")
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
