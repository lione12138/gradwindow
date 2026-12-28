"""Bind reviewed observations to their exact scope and admission authority."""

from __future__ import annotations

import hashlib
import json
from typing import NamedTuple


def observation_fingerprint(record: dict) -> str:
    # A routine refresh of verifiedAt alone cannot clear a review.
    values = {key: value for key, value in record.items() if key != "verifiedAt"}
    return hashlib.sha256(json.dumps(values, sort_keys=True).encode()).hexdigest()


class JointAdmission(NamedTuple):
    university: str
    programme: str
    source: str
    fingerprint: str
    evidence_hash: str
    clock_excerpt: str | None = None
    clock: str | None = None


# Partner-hosted deadlines are accepted only as reviewed. The fingerprint covers
# all URLs, submission route, cycle, eligibility and quoted evidence. These pages
# confer no authority over other programmes or any proposed opening dates.
_PARTNER_DEADLINES = {
    "wageningen-european-masters-in-food-studies-msc-september-2027-non-eu-efta": "73f8c637502580f5d7828d4e0142975d15bb976c7d1ff17943d84f18b4f9abab",
    "wageningen-european-masters-in-food-studies-msc-september-2027-eu-efta": "338768b478f9fa707552bfdc79532ceb0fae4ee39c0fbafe54802f8536945743",
    "wageningen-masters-in-water-technology-joint-degree-msc-september-2027-non-eu-eea-swiss": "0943457421b7f567236cd365a643ac1c0cc3d978e2f94162f7bab231495e2704",
    "wageningen-masters-in-water-technology-joint-degree-msc-september-2027-eu-eea-except-dutch": "fc97d67b8b54f5d0867e447357e8e0e094570762cb6f7c515c463652448828d8",
    "korea-university-education-ntust-dual-master-september-2027": "f417c3acaff2ff63d38002cf5ac8c81cde259e1c0d4bf8005d7925d3064eb88f",
}


def reviewed_partner_deadline(record: dict) -> bool:
    expected = _PARTNER_DEADLINES.get(record.get("id"))
    return expected is not None and observation_fingerprint(record) == expected


# Joint degrees administered by the awarding partner. A partner URL never
# becomes an official domain for unrelated courses, policies or future cycles.
JOINT_ADMISSIONS = {
    "reading-hainan-fintech-msc-september-2027-rolling": JointAdmission(
        "university-of-reading",
        "reading-hainan-fintech-msc",
        "https://come.tju.edu.cn/info/1013/19533.htm",
        "690eb3fc18015bb25eb175cf5dd4fe308bf2fa589e2f12132deaa36d5a2a026d",
        "8d306aa7c57b64e9b22076fd7f382a0e74ba79410ac7a06b18aa742fb69e1ff0",
    ),
    "reading-hainan-green-finance-msc-september-2027-rolling": JointAdmission(
        "university-of-reading",
        "reading-hainan-green-finance-msc",
        "https://come.tju.edu.cn/info/1013/19533.htm",
        "b8701b84b2ed542943dc9491f069429c8ebed56d8dd6136076913969ed7e2941",
        "4711903a172408a0f9e8155e8aba6998dd0f1295699293053005e87df2d99560",
    ),
    "geneva-international-dispute-settlement-mids-llm-2027-28-round-2": JointAdmission(
        "university-of-geneva",
        "geneva-international-dispute-settlement-mids-llm",
        "https://mids.ch/admissions/application-procedure/",
        "d8441eb60d161e77d1ee3f169683c900f1652fbc262d83fb623f577620bbc999",
        "ec89cabfe3397d3c70e02bdc2eb3fc52b6cf27c19f71e237369c1f404bde07af",
        "Sunday, 28 February 2027, 23:59 CET Deadline to submit application - Round 2",
        "23:59+01:00",
    ),
    "uzh-comparative-and-international-studies-macis-master-autumn-2027-second-application-period": JointAdmission(
        "university-of-zurich-uzh",
        "uzh-comparative-and-international-studies-macis-master",
        "https://macis.gess.ethz.ch/admission.html",
        "90dce82a23d918fe6b3680b5c29099b62f1bd381436b99d9ef840796e92fc1cb",
        "6f4d0c1eafd97047c897b12cb10b3486f8899529edce3f6093bb7afda21b4efb",
        "Friday, 30 April 2027 11:59AM Central European Summer Time (CEST)",
        "11:59+02:00",
    ),
}


class ReviewedIntake(NamedTuple):
    status: str
    catalogue_hash: str
    fingerprint: str
    evidence_hash: str
    clock_excerpt: str
    clock: str


# These catalogues contain a different intake. The department separately
# confirmed the new intake, route and submission dates. Bind the exact row we
# examined too, so a later correction cannot inherit this decision.
REVIEWED_INTAKES = {
    # MIT's estimated label names the deadline year, a year before enrolment.
    "mit-data-economics-and-design-of-policy-masters-spring-2028-all": ReviewedIntake(
        "incomplete",
        "8515a40c8e2272c30794b170cd7dcdba2eddeb4a15c3bc8a1c54be406a675420",
        "ad83c378cbeb1b77bb826a291de384d1f35182eb7c97fbeacf2583f566fbac37",
        "53e0585607c0f4aedb9e2804e76d057e86820b6aa074385180c55f516ad7818b",
        "The application deadline is January 15, 2027, at 11:59 PM ET.",
        "23:59-05:00",
    ),
    # The expired spring international round is separate from fall general entry.
    "yonsei-sinchon-campus-education-master-fall-2027-general": ReviewedIntake(
        "parsed",
        "445711a27be8d2bc976a1f74695e9493e375f66c92b08b62f032f3d712060d89",
        "045e56b1b52fa1301dae6a0e8c2d1254caddfbaddd6eb627cba35e07c60a52d2",
        "bca69bc7df5e045f39bac31ef157648102c7a5d4ff15f6578aab297a13086cc3",
        "2027. 4. 6.(화) ~ 4. 13.(화) 17:00마감",
        "17:00+09:00",
    ),
}


def joint_source(record_id, university, url, fingerprint):
    host = JOINT_ADMISSIONS.get(record_id)
    return bool(
        host
        and host.university == university
        and host.source == url
        and host.fingerprint == fingerprint
    )


def joint_proof(proof: dict) -> bool:
    """Restrict a partner's authority to the complete signed-off evidence set."""
    observations = proof.get("observations", {})
    if len(observations) != 1 or proof.get("method") != "reviewed-schedule":
        return False
    key, signature = next(iter(observations.items()))
    if not joint_source(
        key, proof.get("universityId"), proof.get("sourceUrl"), signature
    ):
        return False
    host = JOINT_ADMISSIONS[key]
    return (
        proof.get("programmeId") == host.programme
        and observation_fingerprint({"evidence": proof.get("evidence")})
        == host.evidence_hash
    )
