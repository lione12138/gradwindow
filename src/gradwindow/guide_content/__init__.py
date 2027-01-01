"""Reviewed admissions comparisons. The tracker owns dates and application status."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Programme:
    university: str
    anchor: str
    name: str
    distinction: str
    rule: str
    action: str
    sources: tuple[tuple[str, str], ...]
    tracker_id: str | None = None

    @property
    def school_label(self) -> str:
        return self.name.partition(" · ")[0]

    @property
    def degree_label(self) -> str:
        return self.name.partition(" · ")[2] or self.name


@dataclass(frozen=True)
class Comparison:
    slug: str
    label: str
    title: str
    description: str
    reviewed: str
    subjects: tuple[str, ...]
    introduction: str
    programmes: tuple[Programme, ...]
    question: str
    example: str
    takeaway: str
