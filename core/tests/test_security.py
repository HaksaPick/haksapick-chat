"""Security regressions use synthetic data and no real LLM credentials."""
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
import pytest
from fastapi.testclient import TestClient
from app.main import create_app
from app.security import MAX_BODY_BYTES, MAX_CONTEXT_BYTES, MAX_CONCURRENT, serialize_context, ContextLimit
from app.schemas.dialogue import DialogueRequest, DialogueInterpretation

PATH = "/internal/haksapick/interpret"
AUTH = {"X-HaksaPick-Internal-Token": "synthetic-test-token"}


class Fake:
    def __init__(self):
        self.calls = 0

    def interpret(self, request):
        self.calls += 1
        return DialogueInterpretation(decision="no_change", assistant_message="안내")


@pytest.fixture(autouse=True)
def token(monkeypatch):
    monkeypatch.setenv("HAKSAPICK_CORE_INTERNAL_TOKEN", AUTH["X-HaksaPick-Internal-Token"])


def test_body_limit_including_chunked_without_model_call():
    fake = Fake()
    with TestClient(create_app(fake)) as client:
        response = client.post(PATH, headers=AUTH, content=b"x" * (MAX_BODY_BYTES + 1))
        assert response.status_code == 413
        response = client.post(PATH, headers=AUTH, content=iter([b"x" * MAX_BODY_BYTES, b"x"]))
        assert response.status_code == 413
    assert fake.calls == 0


def test_context_limit_preserves_confirmed_settings_and_rejects_before_model():
    fake = Fake()
    body = {"message": "안녕", "preference_version": 0,
            "confirmed_preferences": {"conditions": [
                {"condition_id": str(i), "scope": "가" * 80, "text": "가" * 300,
                 "polarity": "exclude"} for i in range(100)]},
            "recent_history": [{"role": "user", "content": "가" * 2000} for _ in range(12)]}
    with pytest.raises(ContextLimit):
        serialize_context(DialogueRequest.model_validate(body))
    with TestClient(create_app(fake)) as client:
        r = client.post(PATH, headers=AUTH, json=body)
        assert r.status_code == 413
        assert r.json()["detail"] == "context_limit"
    assert fake.calls == 0
    assert len(serialize_context(DialogueRequest(message="현장실습", preference_version=0)).encode()) < MAX_CONTEXT_BYTES


def test_core_concurrency_gate_and_recovery():
    entered, release = Event(), Event()
    lock = Lock()
    class Blocking:
        calls = 0
        def interpret(self, request):
            with lock:
                self.calls += 1
                if self.calls == MAX_CONCURRENT:
                    entered.set()
            if not release.wait(10):
                raise RuntimeError("test timeout")
            return DialogueInterpretation(decision="no_change", assistant_message="안내")

    fake = Blocking()
    with TestClient(create_app(fake)) as client, ThreadPoolExecutor(max_workers=MAX_CONCURRENT) as pool:
        def call():
            return client.post(PATH, headers=AUTH, json={"message": "안녕", "preference_version": 0})
        futures = [pool.submit(call) for _ in range(MAX_CONCURRENT)]
        try:
            assert entered.wait(8)
            assert call().status_code == 429
            assert fake.calls == MAX_CONCURRENT
        finally:
            release.set()
        assert all(f.result(timeout=10).status_code == 200 for f in futures)
        assert call().status_code == 200


def test_core_slot_released_after_failure():
    class Fails:
        def interpret(self, request):
            raise RuntimeError("synthetic error")
    with TestClient(create_app(Fails())) as client:
        for _ in range(MAX_CONCURRENT + 1):
            assert client.post(PATH, headers=AUTH, json={"message": "안녕", "preference_version": 0}).status_code == 503

def test_optional_academic_profile_is_validated_and_serialized_without_owner():
    import json
    from pydantic import ValidationError
    request=DialogueRequest(message="안녕",preference_version=3,academic_profile={"year":4,"enrollment_status":"enrolled"})
    profile=json.loads(serialize_context(request))["academic_profile"]
    assert profile["year"]==4 and profile["enrollment_status"]=="enrolled"
    assert profile["department"] is None
    assert "owner_id" not in profile
    assert "academic_profile" not in json.loads(serialize_context(DialogueRequest(message="안녕",preference_version=0)))
    for value in ({"year":"4"},{"year":True},{"year":11},{"owner_id":"other"},{"previous_term_gpa":4.5,"gpa_scale":4.0}):
        with pytest.raises(ValidationError):
            DialogueRequest(message="안녕",preference_version=0,academic_profile=value)
