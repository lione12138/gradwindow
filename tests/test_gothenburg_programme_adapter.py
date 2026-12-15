from gradwindow.programme_adapters.gothenburg import (
    APPLICATION_URL,
    CATALOG_URL,
    GothenburgAdapter,
)


def test_gothenburg_reads_the_current_master_lists_and_repairs_the_mislink() -> None:
    catalogue = """
      <main role="main">
        <ul class="gu-linklist">
          <li><a href="/en/study-gothenburg/master-of-science-programme-in-finance-s2fic">
            Finance (1 year)</a></li>
          <li><a href="/en/study-gothenburg/master-of-science-programme-in-finance-s2fic">
            International Business and Trade</a></li>
          <li><a href="https://example.org/en/study-gothenburg/not-official">
            Unofficial programme</a></li>
        </ul>
        <a href="/en/study-gothenburg/study-options/find-courses">Find courses</a>
        <ul class="gu-linklist">
          <li><a href="/en/study-gothenburg/master-of-science-programme-in-finance-s2fic">
            Finance (1 year)</a></li>
        </ul>
      </main>
    """
    pages = {
        CATALOG_URL: catalogue,
        APPLICATION_URL: "<p>Apply to up to four programs. General entry requirements.</p>",
    }

    catalog = GothenburgAdapter(
        minimum_expected_programmes=2
    ).parse_catalog_from_fetcher(pages.__getitem__)

    assert catalog.application_opens_at is None
    assert [(item.id, item.source_url) for item in catalog.programmes] == [
        (
            "gothenburg-finance-1-year-master",
            "https://www.gu.se/en/study-gothenburg/master-of-science-programme-in-finance-s2fic",
        ),
        (
            "gothenburg-international-business-and-trade-master",
            "https://www.gu.se/en/study-gothenburg/master-of-science-in-international-business-and-trade-s2ifo",
        ),
    ]
    assert all(
        item.degree_type == "Master" and not item.windows for item in catalog.programmes
    )
