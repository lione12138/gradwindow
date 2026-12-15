import pytest

from gradwindow.programme_adapters.brown import BrownAdapter

HTML = """<div class="views-row"><div class="term-item hidden">Master Program</div><div class="views-field-field-program-degree-type">Sc.M.</div><h2><a href="/graduate-program/computer-science-scm">Computer Science</a></h2></div><div class="views-row"><div class="term-item">Doctoral Program</div><div class="views-field-field-program-degree-type">Ph.D.</div><h2><a href="/phd">History</a></h2></div>"""


def test_brown_keeps_only_master_cards() -> None:
    catalog = BrownAdapter(minimum_expected_programmes=1).parse_catalog(HTML)
    assert [item.id for item in catalog.programmes] == ["brown-computer-science-scm"]
    assert catalog.programmes[0].degree_type == "Sc.M."


def test_brown_accepts_master_labels_in_current_catalogue() -> None:
    html = """
    <div class="views-row">
      <div class="term-item hidden">Master's Program, Professional Education</div>
      <div class="views-field-field-program-degree-type">Sc.M.</div>
      <h2><a href="/graduate-program/healthcare-leadership-scm">Healthcare Leadership</a></h2>
    </div>
    <div class="views-row">
      <div class="term-item hidden">Master’s Program</div>
      <div class="views-field-field-program-degree-type">Sc.M.</div>
      <h2><a href="/graduate-program/computer-science-scm">Computer Science</a></h2>
    </div>
    <div class="views-row">
      <div class="term-item hidden">Doctoral Program, Medical Degree</div>
      <div class="views-field-field-program-degree-type">Ph.D.</div>
      <h2><a href="/graduate-program/computer-science-phd">Computer Science</a></h2>
    </div>
    """

    catalog = BrownAdapter(minimum_expected_programmes=2).parse_catalog(html)

    assert [item.id for item in catalog.programmes] == [
        "brown-computer-science-scm",
        "brown-healthcare-leadership-sc-m",
    ]
    assert all(not item.windows for item in catalog.programmes)
    assert catalog.application_opens_at is None


def test_brown_rejects_truncated_catalogue() -> None:
    with pytest.raises(ValueError, match="expected at least 2"):
        BrownAdapter(minimum_expected_programmes=2).parse_catalog(HTML)
