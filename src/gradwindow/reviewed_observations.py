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
    clock_excerpt: str
    clock: str


# Joint degrees administered by the awarding partner. A partner URL never
# becomes an official domain for unrelated courses, policies or future cycles.
JOINT_ADMISSIONS = {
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
