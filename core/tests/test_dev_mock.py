"""True ASGI/HTTP request-contract checks for the opt-in local Mock Core.

Every test runs through FastAPI routing, internal-token auth, Pydantic validation,
and LangGraph. No Claude key, model API call, Spring server or DB is required.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.dev_mock import create_dev_app

ENDPOINT = "/internal/haksapick/interpret"
AUTH = {"X-HaksaPick-Internal-Token": "local-fixture-token"}
LOOPBACK = ("127.0.0.1", 54321)


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("HAKSAPICK_ENABLE_DEV_MOCK", "1")
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", AUTH["X-HaksaPick-Internal-Token"])
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("HAKSAPICK_CLAUDE_MODEL", raising=False)
    return create_dev_app()


def request(message: str, **kwargs) -> dict:
    return {
        "message": message,
        "preference_version": 0,
        "confirmed_preferences": {"conditions": []},
        "recent_history": [],
        "pending_proposal": None,
        "unresolved_question": None,
        "trace_id": "core-http-contract-test",
        **kwargs,
    }


def test_factory_denies_implicit_mock_mode(monkeypatch):
    monkeypatch.delenv("HAKSAPICK_ENABLE_DEV_MOCK", raising=False)
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", "sample")
    with pytest.raises(RuntimeError, match="ENABLE_DEV_MOCK"):
        create_dev_app()


def test_factory_requires_internal_secret_even_in_mock_mode(monkeypatch):
    monkeypatch.setenv("HAKSAPICK_ENABLE_DEV_MOCK", "1")
    monkeypatch.delenv("HAKSAPICK_CORE_INTERNAL_TOKEN", raising=False)
    with pytest.raises(RuntimeError, match="INTERNAL_TOKEN"):
        create_dev_app()


def test_loopback_only_even_with_valid_internal_token(app):
    with TestClient(app, client=("203.0.113.5", 54321)) as client:
        response = client.post(ENDPOINT, headers=AUTH, json=request("현장실습"))
    assert response.status_code == 403
    assert response.json()["detail"] == "dev_mock_loopback_only"


def test_missing_and_wrong_token_are_rejected(app):
    with TestClient(app, client=LOOPBACK) as client:
        anonymous = client.post(ENDPOINT, json=request("현장실습"))
        wrong = client.post(
            ENDPOINT, headers={"X-HaksaPick-Internal-Token": "bad"}, json=request("현장실습")
        )
    assert anonymous.status_code == 401
    assert wrong.status_code == 401


def test_backend_shape_propose_contains_add_and_exclude_without_proposal_id(app):
    with TestClient(app, client=LOOPBACK) as client:
        response = client.post(
            ENDPOINT, headers=AUTH,
            json=request("현장실습 모집은 포함하고 국가장학금 신청 안내는 제외해줘"),
        )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "decision", "assistant_message", "proposed_changes",
        "clarification", "trace_id", "search_plan",
    }
    assert body["search_plan"] is None
    assert body["decision"] == "propose"
    assert body["clarification"] is None
    assert body["trace_id"] == "core-http-contract-test"
    assert len(body["proposed_changes"]) == 2
    first, second = body["proposed_changes"]
    assert first["operation"] == second["operation"] == "add"
    assert first["condition"] == {
        "scope": "notices", "polarity": "include",
        "strength": "preferred", "text": "현장실습 모집",
    }
    assert second["condition"] == {
        "scope": "notices", "polarity": "exclude",
        "strength": "required", "text": "국가장학금 신청 안내",
    }
    assert first["target_condition_id"] is None
    assert "proposal_id" not in body  # Only the authenticated Backend may issue one.
    assert "confirmed_preferences" not in body  # Core does not store preferences.


@pytest.mark.parametrize("message", ["응", "좋아", "고마워"])
def test_conversational_assent_never_approves(app, message):
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(ENDPOINT, headers=AUTH, json=request(message))
    assert result.status_code == 200
    assert result.json()["decision"] == "no_change"
    assert result.json()["proposed_changes"] == []


def test_unknown_topic_requires_clarification_not_a_guessed_change(app):
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(ENDPOINT, headers=AUTH, json=request("수강신청도 알려줘"))
    assert result.status_code == 200
    body = result.json()
    assert body["decision"] == "ask"
    assert body["clarification"]
    assert body["proposed_changes"] == []


def test_delete_with_ambiguous_existing_conditions_requires_clarification(app):
    confirmed = {"conditions": [
        {"condition_id": "existing-1", "scope": "notices", "polarity": "include",
         "strength": "preferred", "text": "장학금 공지"},
        {"condition_id": "existing-2", "scope": "notices", "polarity": "exclude",
         "strength": "required", "text": "국가장학금 신청 안내"},
    ]}
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(ENDPOINT, headers=AUTH,
                             json=request("그 조건 삭제해줘", confirmed_preferences=confirmed))
    assert result.status_code == 200
    assert result.json()["decision"] == "ask"
    assert result.json()["proposed_changes"] == []


def test_explicit_existing_condition_removal_is_only_a_proposal(app):
    confirmed = {"conditions": [
        {"condition_id": "existing-1", "scope": "notices", "polarity": "include",
         "strength": "preferred", "text": "현장실습 모집"}
    ]}
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(
            ENDPOINT, headers=AUTH,
            json=request("현장실습 모집 조건 삭제해줘", preference_version=5,
                         confirmed_preferences=confirmed),
        )
    assert result.status_code == 200
    body = result.json()
    assert body["decision"] == "propose"
    assert body["proposed_changes"][0]["operation"] == "remove"
    assert body["proposed_changes"][0]["target_condition_id"] == "existing-1"
    assert body["proposed_changes"][0]["condition"] is None


def test_invalid_core_body_is_rejected_by_pydantic(app):
    with TestClient(app, client=LOOPBACK) as client:
        empty = client.post(ENDPOINT, headers=AUTH, json=request(""))
        forged_owner = client.post(ENDPOINT, headers=AUTH,
                                   json=request("현장실습", user_id="someone-else"))
        oversize = client.post(ENDPOINT, headers=AUTH, json=request("x" * 2001))
    assert empty.status_code == 422
    assert forged_owner.status_code == 422
    assert oversize.status_code == 422


def test_search_and_optional_proposal_http_contract(app):
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(ENDPOINT, headers=AUTH,
                             json=request("AI 인턴이랑 현장실습 공지를 받고 싶어", notice_search_enabled=True))
    assert result.status_code == 200
    body = result.json()
    assert body["decision"] == "propose"
    assert body["search_plan"]["mode"] == "search"
    assert body["search_plan"]["groups"] == [["AI", "인턴"], ["현장실습"]]
    assert len(body["proposed_changes"]) == 2
    assert "proposal_id" not in body


def test_followup_search_http_contract_without_preference_changes(app):
    with TestClient(app, client=LOOPBACK) as client:
        result = client.post(ENDPOINT, headers=AUTH,
                             json=request("그중 대전만 보여줘", notice_search_enabled=True,
                                          recent_notice_ids=["900001", "900002", "900004"]))
    assert result.status_code == 200
    body = result.json()
    assert body["decision"] == "no_change"
    assert body["proposed_changes"] == []
    assert body["search_plan"]["mode"] == "refine"
    assert body["search_plan"]["groups"] == [["대전"]]
