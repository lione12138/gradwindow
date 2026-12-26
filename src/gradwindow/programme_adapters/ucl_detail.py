"""Bounded monitoring of UCL's current course application-date sections.

This monitor generates review candidates, never publishes application windows.
Course-option sections are isolated before reading any application evidence.
"""

from __future__ import annotations

import hashlib
from dataclasses import asdict
from datetime import date, datetime, timezone
from urllib.parse import parse_qs, urljoin, urlparse

from bs4 import BeautifulSoup

from ..http_client import FetchFailure
from .base import DiscoveredCatalog, DiscoveredProgramme, DiscoveredWindow, Fetcher
from .detail_queue import DetailQueue
from .official_catalog import normalise
from .ucl import CATALOG_URL, programme_name_key
from .ucl_windows import exact_windows


def inspect_detail(html: str, programme: DiscoveredProgramme) -> dict:
    soup = BeautifulSoup(html, "html.parser")
    heading = soup.select_one("h1.course-hero__title")
    option = parse_qs(urlparse(programme.source_url).query).get("option", [])
    scope = None
    if heading and heading.select("[data-course-option]"):
        matches = [
            node
            for node in heading.select("[data-course-option]")
            if programme_name_key(node.get_text(" ", strip=True))
            == programme_name_key(programme.name)
            and (not option or option == [node.get("data-course-option")])
        ]
        if len(matches) != 1:
            raise ValueError(
                "UCL detail course option identity is ambiguous or missing"
            )
        heading = matches[0]
        scope = heading["data-course-option"]
    elif option:
        raise ValueError("UCL detail option scope is missing")
    if not heading or programme_name_key(heading.get_text(" ", strip=True)) != (
        programme_name_key(programme.name)
    ):
        raise ValueError("UCL detail course identity does not match the catalogue")

    def section(selector):
        root = soup.select_one(selector)
        if root is None:
            raise ValueError("UCL detail application-date sections are missing")
        if scope:
            matches = root.find_all(attrs={"data-course-option": scope})
            if len(matches) != 1:
                raise ValueError(
                    "UCL detail section option scope is missing or ambiguous"
                )
            return matches[0]
        if root.select("[data-course-option]"):
            raise ValueError("UCL detail section has an unidentified option scope")
        return root

    fields: dict[str, list[str]] = {}
    key_information = section("#key-information")
    for item in key_information.select(".key-info-item"):
        label = item.select_one(".key-info-item__label")
        value = item.select_one(".key-info-item__value")
        if label and value:
            fields.setdefault(normalise(label.get_text(" ", strip=True)), []).append(
                normalise(value.get_text(" ", strip=True))
            )
    starts = fields.get("Course starts", [])
    if not starts or set(starts) != set(programme.available_intakes):
        raise ValueError("UCL detail intake does not match the catalogue")
    deadlines = fields.get("Application deadlines", [])
    apply_section = section("#apply")
    apply = apply_section.select_one(".apply-chooser")
    if option and deadlines and apply is None:
        text = normalise(apply_section.get_text(" ", strip=True))
        links = apply_section.select("a[href]")
        if len(links) == 1:
            parent = urljoin(programme.source_url, links[0]["href"])
            parsed = urlparse(parent)
            expected = urlparse(programme.source_url)
            if (
                parsed.scheme == expected.scheme == "https"
                and parsed.netloc == expected.netloc == "www.ucl.ac.uk"
                and parsed.path == expected.path
                and not parsed.query
                and parsed.fragment == "apply"
                and text.startswith("Apply for ")
                and " to access this study option." in text
            ):
                return {
                    "status": "apply-via-parent",
                    "parentApplicationUrl": parent,
                    "deadlineText": " | ".join(deadlines),
                    "applicationText": text,
                    "evidenceHash": hashlib.sha256(
                        "\n".join(
                            [programme.name, scope, *starts, *deadlines, text, parent]
                        ).encode()
                    ).hexdigest(),
                }
    if not deadlines or not apply:
        raise ValueError("UCL detail application-date sections are missing")
    apply_text = normalise(apply.get_text(" ", strip=True))
    messages = [
        normalise(node.get_text(" ", strip=True))
        for node in apply.select(".apply-chooser__slot-message")
    ]
    pending = (
        set(deadlines) == {"To be confirmed."}
        and messages == ["The course application dates are to be confirmed."]
        and not apply.select(
            "form, time, [data-application-windows], .apply-chooser__button, .apply-chooser__fallback-link"
        )
    )
    evidence = "\n".join([programme.name, *starts, *deadlines, apply_text])
    result = {
        "status": "dates-to-be-confirmed" if pending else "needs-date-review",
        "deadlineText": " | ".join(deadlines),
        "applicationText": apply_text,
        "evidenceHash": hashlib.sha256(evidence.encode()).hexdigest(),
    }
    if not pending:
        try:
            windows = exact_windows(key_information, apply, programme)
        except ValueError as exc:
            result["reviewReason"] = str(exc)
        else:
            result.update(status="exact-windows", windows=[asdict(w) for w in windows])
    return result


def _select_due(due: list[str], budget: int, priority: dict[str, date]) -> list[str]:
    """Reserve a third of each run, without bypassing DetailQueue's backoff."""
    if budget <= 0:
        return []
    # The stable sort retains least-recently-attempted order for equal ages,
    # including pages with no valid evidence. Keep capacity for discovery.
    urgent = sorted((url for url in due if url in priority), key=priority.__getitem__)
    ordinary = [url for url in due if url not in priority]
    reserved = max(1, round(budget / 3))
    return (urgent[:reserved] + ordinary + urgent[reserved:])[:budget]


def monitor_details(
    catalog: DiscoveredCatalog,
    fetcher: Fetcher,
    previous: dict,
    *,
    budget: int,
    programme_ids: set[str] | None = None,
    queue_state: dict | None = None,
    priority: dict[str, date] | None = None,
) -> None:
    if programme_ids is not None and not programme_ids <= {
        p.id for p in catalog.programmes
    }:
        raise ValueError(
            "UCL requested detail programmes are absent from the catalogue"
        )
    eligible = {
        p.source_url: p
        for p in catalog.programmes
        if p.source_url != CATALOG_URL and p.available_intakes
    }
    # A previous cycle or changed programme identity must never supply current evidence.
    state = {
        url: dict(previous[url])
        for url, p in eligible.items()
        if isinstance(previous.get(url), dict)
        and previous[url].get("intakes") == p.available_intakes
        and previous[url].get("programmeId") == p.id
    }
    queue = DetailQueue(
        {url: [p.id, p.name, p.available_intakes] for url, p in eligible.items()},
        queue_state or {},
        budget=len(eligible),
        legacy_attempts={
            url: entry.get("attemptedAt", "") for url, entry in state.items()
        },
    )
    if programme_ids is not None:
        queue.selected = [
            url for url in queue.selected if eligible[url].id in programme_ids
        ][: max(0, budget)]
    else:
        queue.selected = _select_due(queue.selected, budget, priority or {})
    succeeded, failed = set(), set()
    for p in catalog.programmes:
        p.windows = []
        # Missing intake is a catalogue review issue, not evidence of removed
        # dates. Leave these IDs unvisited so shared replacement preserves prior
        # candidates, and reserve detail requests for courses we can validate.
        p.parse_status = (
            "needs-review"
            if p.source_url != CATALOG_URL and not p.available_intakes
            else "catalogue-only"
        )
    attempted = 0
    for url in queue.selected:
        p = eligible[url]
        now = datetime.now(timezone.utc).isoformat()
        entry = {
            "programmeId": p.id,
            "intakes": p.available_intakes,
            "attemptedAt": now,
        }
        attempted += 1
        try:
            result = inspect_detail(fetcher(url), p)
        except (FetchFailure, ValueError) as exc:
            entry.update(
                status="fetch-failed"
                if isinstance(exc, FetchFailure)
                else "needs-page-review"
            )
            entry["error"] = str(exc)[:500]
            if isinstance(exc, FetchFailure) and exc.status_code is not None:
                entry["httpStatus"] = exc.status_code
                if exc.status_code == 403:
                    # Keep the original timestamp across access denials only.
                    # The verifier still checks identity, content and expiry.
                    prior = state.get(url, {})
                    if prior.get("status") == "exact-windows":
                        entry["lastExact"] = prior
                    elif (
                        prior.get("status") == "fetch-failed"
                        and prior.get("httpStatus") == 403
                    ):
                        if isinstance(prior.get("lastExact"), dict):
                            entry["lastExact"] = prior["lastExact"]
                        if "invalidatedAt" in prior:
                            entry["invalidatedAt"] = prior["invalidatedAt"]
                    elif prior:
                        # An intervening error or contradiction still invalidates
                        # older manual receipts after access becomes blocked.
                        entry["invalidatedAt"] = prior.get("attemptedAt") or "unknown"
            catalog.warnings.append({"sourceUrl": url, "reason": entry["status"]})
            state[url] = entry
            failed.add(p.id)
            queue.record_error(url, exc)
            # Stop after transport failure: do not consume the remaining fallback
            # allowance against a blocked/rate-limited upstream.
            if isinstance(exc, FetchFailure):
                break
        else:
            windows = result.pop("windows", [])
            entry.update(result, checkedAt=now, windowCount=len(windows))
            state[url] = entry
            p.deadline_text = result["deadlineText"]
            p.evidence_document_hash = result["evidenceHash"]
            if result["status"] in {"exact-windows", "dates-to-be-confirmed"}:
                succeeded.add(p.id)
                p.windows = [DiscoveredWindow(**w) for w in windows]
                p.parse_status = "parsed" if windows else "no-deadline"
                p.application_url = p.source_url + "#apply"
                p.retrieval_method = "official-course-detail-html"
            else:
                failed.add(p.id)
                p.parse_status = "needs-review"
                catalog.warnings.append({"sourceUrl": url, "reason": result["status"]})
            queue.record(url, result["status"], checked=p.id in succeeded)
    catalog.adapter_state["detailMonitor"] = state
    catalog.diagnostics.update(
        detailWindowDiscovery="bounded-exact-window-discovery",
        detailSucceededProgrammeIds=sorted(succeeded),
        detailFailedProgrammeIds=sorted(failed),
        detailUnvisitedProgrammeIds=sorted(
            {p.id for p in catalog.programmes} - succeeded - failed
        ),
    )
    catalog.diagnostics["detailMonitor"] = {
        "eligiblePages": len(eligible),
        "eligibleOptionRoutes": sum(
            bool(urlparse(p.source_url).query) for p in catalog.programmes
        ),
        "attemptedThisRun": attempted,
        "unvisitedPages": len(eligible) - len(state),
        "lastObservedStatusCounts": {
            status: sum(entry.get("status") == status for entry in state.values())
            for status in (
                "dates-to-be-confirmed",
                "needs-date-review",
                "needs-page-review",
                "fetch-failed",
                "apply-via-parent",
                "exact-windows",
            )
        },
    }
    queue.attach(catalog)
