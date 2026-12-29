from gradwindow.frontend import official_prerequisites
from gradwindow.io import read_json
from gradwindow.paths import APPLICATIONS_PATH
from gradwindow.programme_adapters import glasgow
from gradwindow.window_reviews import window_reviews


def test_official_prerequisites_require_the_reviewed_observation():
    rows = read_json(APPLICATIONS_PATH)["applications"]
    reviews = window_reviews(rows)
    original = next(
        row
        for row in rows
        if row["universityId"] != glasgow.UNIVERSITY_ID
        and row["id"] in reviews
        and reviews[row["id"]].prerequisite
    )
    key = original["id"]
    expected = reviews[key].prerequisite.model_dump(mode="json", by_alias=True)
    assert official_prerequisites([original]) == {key: expected}
    assert not official_prerequisites([{**original, "round": "changed"}])
    assert "dataStatus" not in original


def test_glasgow_conditions_stay_with_the_proven_official_round():
    row = {
        "id": "round",
        "universityId": glasgow.UNIVERSITY_ID,
        "sourceUrl": glasgow.CATALOG_URL,
        "evidence": f"{glasgow.ONCE_PER_YEAR} {glasgow.ATAS_OFFER}",
    }
    changes = [
        {"evidence": glasgow.ATAS_OFFER},
        {"sourceUrl": ""},
        {"trustStatus": "needs-review"},
        {"trustStatus": "source-unavailable"},
        {"dataStatus": "predicted"},
        {"dataStatus": "recurring"},
        {"basedOnRecordId": row["id"]},
        {"policyCheckedAt": None},
    ]
    other = [{**row, **change, "id": str(i)} for i, change in enumerate(changes)]
    conditions = official_prerequisites([row, *other])
    assert set(conditions) == {"round"}
    assert "once per programme" in conditions["round"]["shortText"]
    assert "ATAS" in conditions["round"]["text"]
    assert conditions["round"]["sourceUrl"] == row["sourceUrl"]
