import pytest

from gradwindow.programme_adapters import seu


def test_seu_page_breaks_keep_the_school_and_teaching_medium() -> None:
    rows = seu._catalogue_rows(
        [
            [
                ["School/College/Dept.", "Specialty", "Duration (years)"],
                ["School of Architecture", "Architecture", "3"],
            ],
            [
                ["", "Architecture(English-\ntaught)", "3"],
                [None, "Landscape Architecture", "3"],
            ],
        ]
    )
    assert rows[1] == ("School of Architecture", "Architecture (English-taught)", "3")
    assert rows[2] == ("School of Architecture", "Landscape Architecture", "3")


@pytest.mark.parametrize(
    "row",
    [
        [None, "Architecture", "3"],
        ["School of Architecture", "Architecture", "4"],
        ["School of Architecture", "", "3"],
        ["School of Architecture", "Architecture"],
    ],
)
def test_seu_rejects_dangling_faculties_and_incomplete_rows(row) -> None:
    with pytest.raises(ValueError, match="SEU"):
        seu._catalogue_rows(
            [[["School/College/Dept.", "Specialty", "Duration (years)"], row]]
        )


@pytest.mark.parametrize("change", ["guide", "csc"])
def test_seu_changed_image_guide_requires_a_new_review(change) -> None:
    pages = {
        seu.CATALOG_PAGE_URL: '<span pdfsrc="/_upload/article/masters.pdf"></span>',
        seu.GUIDE_URL: '<span pdfsrc="/_upload/article/guide.pdf"></span>',
        seu.CSC_URL: '<span pdfsrc="/_upload/article/csc.pdf"></span>',
    }

    def digest(url: str) -> str:
        if url.endswith(f"/{change}.pdf"):
            return "changed"
        return seu.CSC_SHA256 if url.endswith("csc.pdf") else seu.EXPECTED_GUIDE_SHA256

    adapter = seu.SEUAdapter(1, 1, lambda _: (("School of Law", "Law", "3"),), digest)
    with pytest.raises(ValueError, match="visual review"):
        adapter.parse_catalog_from_fetcher(pages.__getitem__)


def test_seu_rejects_duplicate_programmes_and_truncated_catalogues() -> None:
    entry = ("School of Law", "Law", "3")
    with pytest.raises(ValueError, match="duplicate"):
        seu._programmes((entry, entry))
    with pytest.raises(ValueError, match="83"):
        seu.SEUAdapter(catalogue_fetcher=lambda _: (entry,)).parse_catalog_from_fetcher(
            lambda _: '<span pdfsrc="/_upload/article/masters.pdf"></span>'
        )


def test_seu_rejects_foreign_and_ambiguous_attachments() -> None:
    for html in (
        '<span pdfsrc="https://example.org/_upload/article/masters.pdf"></span>',
        '<span pdfsrc="/_upload/article/masters.pdf"></span>' * 2,
    ):
        with pytest.raises(ValueError, match="SEU"):
            seu._embedded_pdf_url(html, seu.CATALOG_PAGE_URL)
