from __future__ import annotations

from gradwindow.programme_adapters.tudelft import (
    CATALOG_URL,
    DATES_URL,
    TUDelftAdapter,
)


def test_tudelft_adapter_extracts_msc_windows() -> None:
    catalog_html = """
    <html><body>
      <a href="/en/education/programmes/masters/ae/msc-aerospace-engineering">
        English | 2 years | Full-time MSc Aerospace Engineering
      </a>
      <a href="/en/education/programmes/masters/cie/msc-civil-engineering">
        English | 2 years | Full-time MSc Civil Engineering
      </a>
      <a href="/en/education/programmes/masters/dfi/msc-design-for-interaction">
        English | 2 years | Full-time MSc Design for Interaction
      </a>
      <a class="card" href="/en/education/programmes/masters/dfi/msc-design-for-interaction">
        <div class="card__contentWrapper">
          <section class="card__content">
            <p class="label label-keywords">English | 2 years | Full-time</p>
            <h3>MSc Design for Interaction | TU Delft</h3>
          </section>
        </div>
      </a>
      <a class="card" href="/en/education/programmes/masters/ae/msc-aerospace-engineering/master-tracks/space">
        <p class="label label-keywords">English | 2 years | Full-time</p>
        <h3>Track: Space</h3>
      </a>
      <a href="/en/education/programmes/masters/tm/msc-technical-medicine">
        Dutch | 3 years | Full-time MSc Technical Medicine
      </a>
    </body></html>
    """
    dates_html = """
    <html><body>
      <table>
        <tr>
          <td>15 October</td>
          <td>Intake of applications for MSc programmes</td>
        </tr>
        <tr>
          <td>15 January (23:59 CET)</td>
          <td>
            Application deadline for Non-EU/EFTA applicants for the MSc programmes
            Aerospace Engineering Applied Mathematics Computer Science Design for Interaction
          </td>
        </tr>
        <tr>
          <td>1 April (23:59 CEST)</td>
          <td>
            Application deadline non-EU/EFTA all other MSc programmes
            Application deadline EU/EFTA applicants all MSc programmes
          </td>
        </tr>
      </table>
    </body></html>
    """
    pages = {
        CATALOG_URL: catalog_html,
        DATES_URL: dates_html,
    }

    catalog = TUDelftAdapter(minimum_expected_programmes=2).parse_catalog_from_fetcher(
        lambda url: pages[url]
    )

    assert [programme.name for programme in catalog.programmes] == [
        "MSc Aerospace Engineering",
        "MSc Civil Engineering",
        "MSc Design for Interaction",
    ]
    assert [
        (
            window.round,
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.source_url,
        )
        for window in catalog.programmes[0].windows
    ] == [
        (
            "Non-EU/EFTA early MSc deadline",
            ["non-eu-efta"],
            "2026-10-15",
            "2027-01-15",
            DATES_URL,
        ),
        (
            "EU/EFTA MSc deadline",
            ["eu-efta"],
            "2026-10-15",
            "2027-04-01",
            DATES_URL,
        ),
    ]
    assert [
        (
            window.round,
            window.applicant_categories,
            window.opens_at,
            window.closes_at,
            window.source_url,
        )
        for window in catalog.programmes[1].windows
    ] == [
        (
            "Main MSc deadline",
            ["all"],
            "2026-10-15",
            "2027-04-01",
            DATES_URL,
        )
    ]
    design = catalog.programmes[2]
    assert design.id == "tu-delft-design-for-interaction-msc"
    assert [(item.applicant_categories, item.closes_at) for item in design.windows] == [
        (["non-eu-efta"], "2027-01-15"),
        (["eu-efta"], "2027-04-01"),
    ]


def test_tudelft_keeps_stable_ids_for_catalogue_title_variants() -> None:
    catalogue = """
      <a href="/en/education/programmes/masters/agp/msc-applied-geophysics">
        English | 2 years | Full-time MSc Applied Geophysics | Explore the Earth’s Subsurface | TU Delft
      </a>
      <a href="/en/education/programmes/masters/gm/msc-geomatics">
        English | 2 years | Full-time MSc Geomatics
      </a>
      <a href="/en/education/programmes/masters/til/msc-transport-infrastructure-and-logistics">
        English | 2 years | Full-time MSc Transport, Infrastructure and Logistcs | TU Delft
      </a>
    """
    dates = """
      <table>
        <tr><td>15 October</td><td>Intake of applications for MSc programmes</td></tr>
        <tr><td>15 January</td><td>Application deadline for Non-EU/EFTA applicants</td></tr>
        <tr><td>1 April</td><td>Application deadline EU/EFTA applicants</td></tr>
      </table>
    """
    pages = {CATALOG_URL: catalogue, DATES_URL: dates}

    catalog = TUDelftAdapter(minimum_expected_programmes=3).parse_catalog_from_fetcher(
        pages.__getitem__
    )

    assert [programme.id for programme in catalog.programmes] == [
        "tu-delft-applied-geophysics-msc",
        "tu-delft-geomatics-for-the-built-environment-msc",
        "tu-delft-transport-infrastructure-and-logistics-msc",
    ]
