"""Check reviewed guidance without deriving admission dates from it."""

from __future__ import annotations

from datetime import date, timedelta

from bs4 import BeautifulSoup

from .io import read_json
from .paths import OPS_DIR, UNIVERSITIES_PATH
from .shared_openings import _digest, _normalise, _official
from .verified_sources import _bound, joint_schedule

WATCHES_PATH = OPS_DIR / "opening-watches.json"

# For change alerts only. A joint institute does not become an official
# domain for the university's ordinary admissions or reviewed deadlines.
_JOINT_NOTICES = {
    (
        "university-of-wollongong",
        "2027",
        "https://uowji.ccnu.edu.cn/info/1023/23921.htm",
    )
}


def watch_text(html, selector):
    matches = BeautifulSoup(html, "html.parser").select(selector)
    if len(matches) != 1:
        return ""
    return _normalise(matches[0].get_text(" ", strip=True))


def _matches_passage(text, excerpt, *, schedule=False):
    # Only reviewed schedules use the explicit omission marker. Guidance
    # and deadline quotes must still be contiguous, including any ellipses.
    quote = _normalise(excerpt)
    if not schedule:
        return bool(quote) and quote in text
    for part in quote.split(" … "):
        if not part:
            return False
        _, found, text = text.partition(part)
        if not found:
            return False
    return True


def check_reviewed_passages(policies, deadlines, today, fetcher, *, schedules=()):
    """Compare exact, opted-in passages without ever refreshing a review or date."""
    domains = {
        s["id"]: s["officialDomains"]
        for s in read_json(UNIVERSITIES_PATH)["universities"]
    }
    pages = {}
    checks = []

    def compare(
        uid,
        url,
        excerpt,
        programme_id,
        field,
        deadline_id=None,
        *,
        application_id=None,
        joint=False,
    ):
        if not joint and not _official(url, domains.get(uid, [])):
            status = "untrusted"
        else:
            if url not in pages:
                try:
                    soup = BeautifulSoup(fetcher(url), "html.parser")
                    # Some universities serve a challenge with HTTP 200.
                    blocked = soup.select_one('script[src*="_Incapsula_Resource"]')
                    pages[url] = (
                        "" if blocked else _normalise(soup.get_text(" ", strip=True))
                    )
                except Exception:
                    pages[url] = ""
            text = pages[url]
            status = "unavailable" if not text else "changed"
            if _matches_passage(text, excerpt, schedule=field == "schedule"):
                status = "matched"
        checks.append(
            {
                "universityId": uid,
                "programmeId": programme_id,
                "deadlineId": deadline_id,
                **({"applicationId": application_id} if application_id else {}),
                "sourceUrl": url,
                "field": field,
                "status": status,
            }
        )

    for policy in policies:
        if not policy.get("watchExcerpts") or policy["verifiedAt"] > today.isoformat():
            continue
        uid = policy["universityId"]
        for pid in policy["programmeIds"]:
            if policy.get("deadlineId"):
                # Keep watching the later submission dates and restrictions on
                # the same page after a short-lived "open" badge has expired.
                for row in deadlines:
                    if (
                        row["programmeId"] != pid
                        or row["universityId"] != uid
                        or row["sourceUrl"] != policy["sourceUrl"]
                        or row["intake"] != policy["intake"]
                        or row["closesAt"] < today.isoformat()
                    ):
                        continue
                    for proof in row["evidence"]:
                        compare(
                            uid,
                            proof["sourceUrl"],
                            proof["excerpt"],
                            pid,
                            "deadline",
                            row["id"],
                        )
                    if limit := row.get("restriction"):
                        compare(
                            uid,
                            limit["sourceUrl"],
                            limit["excerpt"],
                            pid,
                            "restriction",
                            row["id"],
                        )
            elif policy["reviewThrough"] >= today.isoformat():
                compare(uid, policy["sourceUrl"], policy["excerpt"], pid, "guidance")
                if policy.get("portalUrl"):
                    compare(
                        uid, policy["portalUrl"], policy["portalExcerpt"], pid, "portal"
                    )
    # Primary pages already have a source monitor. A supplementary page
    # may supply the actual dates or eligibility rules. Never use a match
    # here to renew the proof or change the published application.
    for row, proof in schedules:
        if proof.get("method") != "reviewed-schedule" or not _bound(row, proof, today):
            continue
        for evidence in proof.get("evidence", []):
            url = evidence["sourceUrl"]
            if evidence.get("watchExcerpt") is True and url != row["sourceUrl"]:
                compare(
                    row["universityId"],
                    url,
                    evidence["excerpt"],
                    row["scopeId"],
                    "schedule",
                    application_id=row["id"],
                    joint=joint_schedule(proof, evidence),
                )
    return checks


def watch_scope(groups, uid, intake):
    return sorted(
        g["scope"]["membershipHash"]
        for g in groups
        if g["scope"]["universityId"] == uid
        and g["scope"]["intake"] == intake
        and g["reviewedDeadlines"] == g["scope"]["count"]
        and not g["changed"]
        and not g["followUps"]
    )


def check_watches(groups, today, fetcher):
    """Defer only unchanged reviewed groups. Standalone notices only raise alerts."""
    domains = {
        s["id"]: s["officialDomains"]
        for s in read_json(UNIVERSITIES_PATH)["universities"]
    }
    pages = {}
    reports = []
    waiting = set()
    for rule in read_json(WATCHES_PATH):
        uid, intake = rule["universityId"], rule["intake"]
        notice_only = rule.get("noticeOnly") is True
        keys = [] if notice_only else watch_scope(groups, uid, intake)
        reasons = []
        if not notice_only and (not keys or _digest(keys) != rule.get("groupsHash")):
            reasons.append("scope-changed")
        reviewed = date.fromisoformat(rule["reviewedAt"])
        due = date.fromisoformat(rule["recheckOn"])
        if not (reviewed <= today < due <= reviewed + timedelta(days=30)):
            reasons.append("review-due")
        if not rule["reviewedBy"].strip() or not rule["pages"]:
            reasons.append("missing-review")
        sources = []
        for page in rule["pages"]:
            url = page["url"]
            joint = (
                notice_only and uid in domains and (uid, intake, url) in _JOINT_NOTICES
            )
            if not joint and not _official(url, domains.get(uid, [])):
                status = "untrusted"
            else:
                if url not in pages:
                    try:
                        pages[url] = fetcher(url)
                    except Exception:
                        pages[url] = ""
                observed = watch_text(pages[url], page["selector"])
                status = (
                    "unchanged"
                    if observed and _digest(observed) == page["textHash"]
                    else ("changed" if observed else "unavailable")
                )
            if status != "unchanged":
                reasons.append(status)
            sources.append({**page, "status": status})
        if not notice_only and not reasons:
            waiting.update(keys)
        reports.append(
            {
                "universityId": uid,
                "intake": intake,
                "pages": sources,
                "recheckOn": rule["recheckOn"],
                "reasons": reasons,
                "groups": len(keys),
                **({"noticeOnly": True} if notice_only else {}),
            }
        )
        # Locate the changed courses without weakening the all-or-nothing
        # check above. Ignore missing or inconsistent diagnostic baselines.
        baseline = rule.get("reviewedMembershipHashes")
        if (
            "scope-changed" in reasons
            and isinstance(baseline, list)
            and _digest(baseline) == rule["groupsHash"]
        ):
            changed = set(keys).difference(baseline)
            reports[-1]["scopeChanges"] = {
                "newOrChanged": sorted(changed),
                "noLongerMatched": sorted(set(baseline).difference(keys)),
                "programmeIds": sorted(
                    {
                        pid
                        for group in groups
                        if group["scope"]["membershipHash"] in changed
                        for pid in group["programmeIds"]
                    }
                ),
            }
    # Keep the last week actionable even before a scheduled recheck.
    deferred = []
    for group in groups:
        scope = group["scope"]
        day = date.fromisoformat(scope["closesAt"])
        if scope["deadlineSemantics"] == "before":
            day -= timedelta(days=1)
        if scope["membershipHash"] in waiting and day > today + timedelta(days=7):
            deferred.append(scope["membershipHash"])
    return reports, deferred
