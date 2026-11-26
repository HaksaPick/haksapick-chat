import hashlib

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.notice.pipeline import RecommendationPipeline
from app.security import MAX_BODY_BYTES, RECOMMEND_PATH
from test_recommendation_pipeline import Common, Personal
from test_recommendation_policy import inputs, NOW

HEADERS = {"X-HaksaPick-Internal-Token": "test-only-token"}


def row(cid=1, site="board-a"):
    n = inputs().notice
    return {"notice_id": cid, "site_id": site, "title": n.title, "body": n.content,
            "url": n.source_url, "posted_at": "2026-11-25",
            "content_hash": hashlib.sha256(f"{n.title}\n{n.content}".encode()).hexdigest()}


def payload():
    req = inputs()
    return {"preference_version": 3,
            "confirmed_preferences": req.confirmed_preferences.model_dump(mode="json"),
            "academic_profile": req.academic_profile.model_dump(mode="json"),
            "selected_site_ids": ["board-a"], "notices": [row()]}


@pytest.fixture(params=["basic", "langgraph"])
def setup(monkeypatch, request):
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "test-only-token")
    common, personal = Common(), Personal()
    calls = []
    def factory():
        calls.append(True)
        return RecommendationPipeline(common, personal, analysis_revision="mock",
                                      engine=request.param, cache_capacity=0)
    client = TestClient(create_app(recommendation_factory=factory, clock=lambda: NOW))
    return client, common, personal, calls


def test_round_trip_and_scope(setup):
    client, common, personal, _ = setup
    p = payload()
    p["notices"].append(row(2, "other"))
    response = client.post(RECOMMEND_PATH, json=p, headers=HEADERS)
    assert response.status_code == 200
    r = response.json()
    assert r["status"] == "complete" and r["preference_version"] == 3
    assert r["input_count"] == 2 and r["excluded_notice_ids"] == ["2"]
    assert r["results"][0]["notice_id"] == "1"
    assert r["results"][0]["primary_bucket"] == "recommend"
    assert r["results"][0]["notice_version"] == p["notices"][0]["content_hash"]
    assert common.calls == ["1"] and personal.calls == [("1", 3)]


def test_empty_scope_never_means_all(setup):
    client, common, personal, _ = setup
    p = payload()
    p["selected_site_ids"] = []
    r = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert r["status"] == "complete" and r["excluded_notice_ids"] == ["1"]
    assert not r["results"] and not common.calls and not personal.calls


def test_partial_and_total_failures_visible(setup):
    client, common, personal, _ = setup
    p = payload()
    p["notices"].append(row(2))
    common.fail.add("1")
    r = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert r["status"] == "partial" and r["failures"][0]["notice_id"] == "1"
    assert r["results"][0]["notice_id"] == "2"
    common.fail.add("2")
    r = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert r["status"] == "failed" and len(r["failures"]) == 2
    assert "PRIVATE_PROVIDER_ERROR" not in str(r)


def test_auth_body_limit_and_missing_config(setup, monkeypatch):
    client, common, _, calls = setup
    assert client.post(RECOMMEND_PATH, json=payload()).status_code == 401
    assert client.post(RECOMMEND_PATH, json=payload(),
                       headers={"X-HaksaPick-Internal-Token":"wrong"}).status_code == 401
    assert client.post(RECOMMEND_PATH, content=b"x"*(MAX_BODY_BYTES+1),
                       headers=HEADERS).status_code == 413
    monkeypatch.delenv("HAKSAPICK_CORE_INTERNAL_TOKEN")
    assert client.post(RECOMMEND_PATH, json=payload(), headers=HEADERS).status_code == 503
    assert not common.calls and not calls


@pytest.mark.parametrize("kind", ["user_id", "bool_version", "duplicate", "hash", "limit",
                                  "duplicate_scope", "blank_body", "missing_scope"])
def test_invalid_input_before_factory(setup, kind):
    client, common, personal, calls = setup
    p = payload()
    if kind == "user_id":
        p["user_id"] = "other-user"
    elif kind == "bool_version":
        p["preference_version"] = True
    elif kind == "duplicate":
        p["notices"].append(row())
    elif kind == "hash":
        p["notices"][0]["content_hash"] = "0"*64
    elif kind == "limit":
        p["notices"] = [row(i) for i in range(1,5)]
    elif kind == "duplicate_scope":
        p["selected_site_ids"] = ["board-a", "board-a"]
    elif kind == "blank_body":
        n = p["notices"][0]
        n["body"] = ""
        n["content_hash"] = hashlib.sha256(f"{n['title']}\n".encode()).hexdigest()
    else:
        del p["selected_site_ids"]
    r = client.post(RECOMMEND_PATH, json=p, headers=HEADERS)
    assert r.status_code == 422
    assert r.json()["detail"] in {"invalid_request", "invalid_notice_batch"}
    assert not calls and not common.calls and not personal.calls


def test_real_provider_disabled_by_default(monkeypatch):
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "test-only-token")
    monkeypatch.delenv("HAKSAPICK_RECOMMENDATION_ENABLED", raising=False)
    r = TestClient(create_app()).post(RECOMMEND_PATH, json=payload(), headers=HEADERS)
    assert r.status_code == 503 and r.json()["detail"] == "recommendation_disabled"


def test_persistent_cache_round_trip_and_revision_binding(setup):
    client, common, personal, _ = setup
    p = payload()
    first = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert first["cache_hits"] == 0 and len(first["common_analyses"]) == 1
    p["cached_analyses"] = first["common_analyses"]
    p["preference_version"] = 4
    second = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert second["cache_hits"] == 1 and common.calls == ["1"]
    assert personal.calls == [("1", 3), ("1", 4)]
    p["cached_analyses"][0]["analysis_revision"] = "old-revision"
    third = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert third["cache_hits"] == 0 and common.calls == ["1", "1"]
    p["cached_analyses"] = third["common_analyses"]
    p["cached_analyses"][0]["analysis"]["content_sha256"] = "0" * 64
    fourth = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert fourth["cache_hits"] == 0 and common.calls == ["1", "1", "1"]


def test_cache_preserved_when_personal_analysis_fails(setup):
    client, common, personal, _ = setup
    personal.fail.add("1")
    p = payload()
    first = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert first["status"] == "failed" and len(first["common_analyses"]) == 1
    personal.fail.clear()
    p["cached_analyses"] = first["common_analyses"]
    second = client.post(RECOMMEND_PATH, json=p, headers=HEADERS).json()
    assert second["status"] == "complete" and second["cache_hits"] == 1
    assert common.calls == ["1"]


def test_malformed_cached_analysis_is_miss(setup):
    client, common, _, _ = setup
    p = payload()
    p["cached_analyses"] = [{"analysis_revision": "mock", "analysis": {"notice_id": "1"}}]
    response = client.post(RECOMMEND_PATH, json=p, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["cache_hits"] == 0 and common.calls == ["1"]
