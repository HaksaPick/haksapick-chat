"""Policy tests: no provider calls, both runners retain the same public contract."""
import pytest
from pydantic import ValidationError
from app.schemas.dialogue import DialogueRequest
from app.schemas.model_dialogue import ModelInterpretation
from app.dialogue.workflow import BasicDialogueRunner, LangGraphDialogueRunner
from app.guardrails.output import SAFE_MESSAGE


class Fake:
    def __init__(self, result):
        self.result = result
    def interpret(self, request):
        return self.result


def change(polarity, intent, text="장학금 모집", target=None):
    return {"operation": "update" if target else "add", "target_condition_id": target,
            "condition": {"polarity": polarity, "strength_intent": intent, "text": text}}


def model(*ops, message="검토해 주세요."):
    return ModelInterpretation(topic="academic", decision="propose",
                               assistant_message=message, proposed_changes=list(ops))


RUNNERS = [BasicDialogueRunner, LangGraphDialogueRunner]


@pytest.mark.parametrize("runner", RUNNERS)
@pytest.mark.parametrize("polarity,intent,expected,label", [
    ("include", "unspecified", "preferred", "우선 추천"),
    ("exclude", "unspecified", "required", "추천 제외"),
    ("include", "required", "required", "꼭 알려주기"),
    ("exclude", "preferred", "preferred", "가급적 제외"),
    ("include", "preferred", "preferred", "우선 추천"),
    ("exclude", "required", "required", "추천 제외"),
])
def test_strength_mapping_and_truthful_explanation(runner, polarity, intent, expected, label):
    response = runner(Fake(model(change(polarity, intent)))).run(
        DialogueRequest(message="학사 공지 설정", preference_version=0))
    assert response.proposed_changes[0].condition.strength == expected
    assert label in response.assistant_message
    assert ("기본 설정" in response.assistant_message) == (intent == "unspecified")
    assert "승인하면 저장" in response.assistant_message
    assert "strength_intent" not in response.model_dump_json()


@pytest.mark.parametrize("runner", RUNNERS)
def test_d12_independent_strength_and_no_model_generated_contradiction(runner):
    response = runner(Fake(model(
        change("include", "unspecified", "교내 장학금 모집"),
        change("exclude", "required", "외부 공모전 모집"),
        message="두 조건을 모두 필수로 설정할까요?",
    ))).run(DialogueRequest(message="교내 장학금 모집은 포함하고 외부 공모전 모집은 반드시 제외해줘.",
                            preference_version=0))
    assert [op.condition.strength for op in response.proposed_changes] == ["preferred", "required"]
    assert "교내 장학금 모집" in response.assistant_message and "별도 요청이 없어" in response.assistant_message
    assert "‘우선 추천’으로" in response.assistant_message and "‘추천 제외’로" in response.assistant_message
    assert "우선 추천" in response.assistant_message and "추천 제외" in response.assistant_message
    assert "모두 필수" not in response.assistant_message


@pytest.mark.parametrize("runner", RUNNERS)
@pytest.mark.parametrize("polarity,intent,expected", [
    ("include", "unspecified", "required"),
    ("include", "preferred", "preferred"),
    ("exclude", "unspecified", "required"),
    ("exclude", "preferred", "preferred"),
])
def test_update_preserves_strength_unless_explicit_or_polarity_changes(runner, polarity, intent, expected):
    request = DialogueRequest(message="기존 조건 수정", preference_version=1,
        confirmed_preferences={"conditions": [{"condition_id": "c1", "polarity": "include",
            "strength": "required", "text": "장학금"}]})
    result = runner(Fake(model(change(polarity, intent, target="c1")))).run(request)
    assert result.proposed_changes[0].condition.strength == expected
    assert ("기존 중요도를 유지해" in result.assistant_message) == (polarity == "include" and intent == "unspecified")
    assert request.confirmed_preferences.conditions[0].strength == "required"


@pytest.mark.parametrize("runner", RUNNERS)
def test_polarity_change_uses_new_default(runner):
    request = DialogueRequest(message="장학금 제외로 변경", preference_version=1,
        confirmed_preferences={"conditions": [{"condition_id": "c1", "polarity": "include",
            "strength": "preferred", "text": "장학금"}]})
    response = runner(Fake(model(change("exclude", "unspecified", target="c1")))).run(request)
    assert response.proposed_changes[0].condition.strength == "required"
    assert "기본 설정" in response.assistant_message


@pytest.mark.parametrize("runner", RUNNERS)
def test_unsafe_raw_message_is_not_hidden_by_code_generated_summary(runner):
    response = runner(Fake(model(change("include", "unspecified"), message="<script>bad</script>"))).run(
        DialogueRequest(message="장학금", preference_version=0))
    assert response.decision == "no_change" and response.assistant_message == SAFE_MESSAGE


def test_provider_schema_requires_intent_and_rejects_final_strength():
    for condition in [{"polarity": "include", "text": "장학금"},
                      {"polarity": "include", "text": "장학금", "strength": "required"},
                      {"polarity": "include", "text": "장학금", "strength_intent": "always"}]:
        with pytest.raises(ValidationError):
            ModelInterpretation(topic="academic", decision="propose", assistant_message="검토",
                                proposed_changes=[{"operation": "add", "condition": condition}])


@pytest.mark.parametrize("runner", RUNNERS)
def test_maximum_proposal_message_stays_within_public_contract(runner):
    response = runner(Fake(model(*(change("include", "unspecified", str(i) + "가" * 299) for i in range(8))))).run(
        DialogueRequest(message="설정", preference_version=0))
    assert len(response.assistant_message) <= 2000
    assert all(len(op.condition.text) == 300 for op in response.proposed_changes)


@pytest.mark.parametrize("runner", RUNNERS)
def test_program_recruitment_scope_and_local_modifier_are_preserved(runner):
    request = DialogueRequest(
        message="앞으로 필라테스나 무료 운동 프로그램 모집 공지를 받고 싶어",
        preference_version=0, notice_search_enabled=True)
    response = runner(Fake(model(
        change("include", "unspecified", "필라테스 프로그램 모집"),
        change("include", "unspecified", "무료 운동 프로그램 모집"),
    ))).run(request)
    assert response.decision == "propose" and response.search_plan is None
    assert [op.condition.text for op in response.proposed_changes] == [
        "필라테스 프로그램 모집", "무료 운동 프로그램 모집"]
    assert all(op.condition.strength == "preferred" for op in response.proposed_changes)
    assert request.confirmed_preferences.conditions == []


@pytest.mark.parametrize("runner", RUNNERS)
def test_explicit_broad_topic_and_narrow_exclusion_are_not_rewritten(runner):
    response = runner(Fake(model(
        change("include", "unspecified", "필라테스 관련 공지"),
        change("exclude", "unspecified", "모집 결과 발표"),
    ))).run(DialogueRequest(message="필라테스 관련 공지 전부 받고 모집 결과 발표만 제외해줘",
                            preference_version=0, notice_search_enabled=True))
    assert [op.condition.text for op in response.proposed_changes] == [
        "필라테스 관련 공지", "모집 결과 발표"]
    assert [op.condition.strength for op in response.proposed_changes] == ["preferred", "required"]
