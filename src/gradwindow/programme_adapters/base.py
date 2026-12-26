from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Literal, Protocol, runtime_checkable

Fetcher = Callable[[str], str]


class ProgrammeAdapterError(ValueError):
    reason = "ADAPTER_ERROR"


class ParserZeroResultError(ProgrammeAdapterError):
    reason = "PARSER_ZERO_RESULT"


class OfficialSourceTransportError(ProgrammeAdapterError):
    reason = "TRANSPORT_ERROR"


class ParserError(ProgrammeAdapterError):
    reason = "PARSER_ERROR"


class InconsistentCatalogueError(ParserError):
    """A mixed/partial snapshot must not be reused on the next discovery run."""

    def __init__(self, message: str, urls: list[str]) -> None:
        super().__init__(message)
        self.urls = tuple(urls)


@dataclass(frozen=True, slots=True)
class DeadlineObservation:
    """One source passage for one deadline. A computed date is not a quotation."""

    basis: Literal[
        "exact",
        "general-calendar",
        "relative-year",
        "missing-year",
        "intake-unconfirmed",
        "academic-year-only",
        "scope-unconfirmed",
    ]
    excerpt: str
    date_text: str
    source_url: str


@dataclass(slots=True)
class DiscoveredWindow:
    round: str
    closes_at: str
    applicant_categories: list[str] = field(default_factory=lambda: ["all"])
    opens_at: str | None = None
    intake: str | None = None
    source_url: str | None = None
    opens_at_basis: str | None = None
    deadline_semantics: Literal["on", "before"] = "on"
    opening_evidence: str | None = None
    closing_evidence: str | None = None
    deadline_evidence: DeadlineObservation | None = None


@dataclass(slots=True)
class DiscoveredProgramme:
    id: str
    name: str
    degree_type: str
    faculty: str
    department: str
    source_url: str
    application_url: str
    windows: list[DiscoveredWindow]
    deadline_text: str
    parse_status: str
    retrieval_method: str | None = None
    evidence_quality: str | None = None
    evidence_document_hash: str | None = None
    admission_route: (
        Literal[
            "direct-master",
            "restricted-master",
            "master-phd-embedded",
            "professional-master",
        ]
        | None
    ) = None
    available_intakes: list[str] = field(default_factory=list)
    application_status: Literal["open"] | None = None
    admission_status: Literal["paused"] | None = None
    moratorium_from: str | None = None
    moratorium_to: str | None = None
    # Programme-specific qualifications of a general or relative schedule.
    # Never a source of exact dates or part of an approved programme record.
    policy_context: dict | None = None
    # Optional stable content digest for follow-up notes only. The original
    # document digest is still required for audit and source verification.
    review_content_hash: str | None = None


@dataclass(slots=True)
class DiscoveredCatalog:
    application_opens_at: str | None
    programmes: list[DiscoveredProgramme]
    warnings: list[dict[str, object]] = field(default_factory=list)
    diagnostics: dict[str, object] = field(default_factory=dict)
    adapter_state: dict[str, object] = field(default_factory=dict)


@runtime_checkable
class ProgrammeAdapter(Protocol):
    university_id: str
    catalog_url: str
    intake: str
    application_opens_at_basis: str
    replace_pending_candidates: bool
    window_watch_urls: tuple[str, ...]

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog: ...


class BaseProgrammeAdapter:
    """Compatibility defaults shared by every dedicated programme adapter."""

    intake = "Varies by programme"
    application_opens_at_basis = "official"
    replace_pending_candidates = False
    window_watch_urls: tuple[str, ...] = ()
    catalogue_granularity = "programme-level"

    def parse_catalog_from_fetcher(self, fetcher: Fetcher) -> DiscoveredCatalog:
        return self.parse_catalog(fetcher(self.catalog_url))

    def parse_catalog(self, html: str) -> DiscoveredCatalog:
        raise NotImplementedError
