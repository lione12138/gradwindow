import pytest

from gradwindow.io import read_json, write_json
from gradwindow.undergraduate import (
    GUIDES_PATH,
    load_undergraduate_guides,
    load_undergraduate_windows,
)


@pytest.mark.parametrize("change", ["foreign", "duplicate", "unknown", "dated"])
def test_undergraduate_programme_guides_are_official_and_undated(tmp_path, change):
    guide = read_json(GUIDES_PATH)[0]
    programme = guide["subjects"][0]["programmes"][0]
    if change == "foreign":
        programme["url"] = "https://example.com/programme"
    elif change == "duplicate":
        guide["subjects"][0]["programmes"].append(programme)
    elif change == "unknown":
        guide["universityId"] = "unknown-school"
    else:
        programme["closesAt"] = "2027-06-17"
    path = tmp_path / "guides.json"
    write_json(path, [guide])
    with pytest.raises(ValueError):
        load_undergraduate_guides(path)


def test_polimi_programmes_do_not_inherit_vacancy_dates():
    school = "politecnico-di-milano"
    guide = next(g for g in load_undergraduate_guides() if g["universityId"] == school)
    assert guide["schoolZh"] == "米兰理工大学"
    assert "Architectural Design" in {
        p["name"] for subject in guide["subjects"] for p in subject["programmes"]
    }
    places = [
        w
        for w in load_undergraduate_windows()
        if w["universityId"] == school
        and w["round"].startswith("remaining-places-")
        and w["intake"] == "Fall 2027"
    ]
    assert {(w["round"], w["opensAt"], w["closesAt"]) for w in places} == {
        ("remaining-places-3", "2027-07-19", "2027-07-22"),
        ("remaining-places-4", "2027-08-23", "2027-08-26"),
        ("remaining-places-2", "2027-08-31", "2027-09-02"),
    }
    assert all("Architectural Design" not in w["scope"] for w in places)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"applicantScope": "domestic"}, "applicantScope"),
        ({"eligibilitySourceUrl": "https://example.com/eligible"}, "eligibility"),
        ({"sourceUrl": "https://www.ucas.com/"}, "university deadline"),
        ({"openingSourceUrl": "https://example.com/open"}, "official opening"),
        ({"opensAt": "2028-01-01"}, "opensAt is after closesAt"),
    ],
)
def test_undergraduate_feed_rejects_unpublishable_windows(tmp_path, changes, message):
    path = tmp_path / "undergraduate.json"
    record = load_undergraduate_windows()[0]
    for key in ("school", "schoolZh", "country", "region", "qsRank", "rankDisplay"):
        record.pop(key)
    write_json(path, [{**record, **changes}])

    with pytest.raises(ValueError, match=message):
        load_undergraduate_windows(path)


def test_undergraduate_feed_uses_canonical_university_metadata():
    records = load_undergraduate_windows()
    ucl = next(
        record
        for record in records
        if record["universityId"] == "ucl-university-college-london"
    )
    assert ucl["schoolZh"] == "伦敦大学学院"
    assert ucl["qsRank"] > 0
    assert ucl["applicantScope"] in {"international", "international-and-domestic"}
