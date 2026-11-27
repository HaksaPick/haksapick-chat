from app.security import RANK_PATH
from test_recommendation_api import payload, row, HEADERS, setup


def test_rank_only_no_provider_and_all_candidates(setup):
    client, common, personal, factory = setup
    p = payload()
    request = {k: p[k] for k in ("confirmed_preferences", "selected_site_ids", "notices")}
    request["notices"].append(row(2))
    assert client.post(RANK_PATH, json=request).status_code == 401
    response = client.post(RANK_PATH, json=request, headers=HEADERS)
    assert response.status_code == 200
    assert set(response.json()["notice_ids"]) == {"1", "2"}
    assert not common.calls and not personal.calls and not factory
    request["notices"].append(row(3, "outside"))
    assert client.post(RANK_PATH, json=request, headers=HEADERS).status_code == 422
