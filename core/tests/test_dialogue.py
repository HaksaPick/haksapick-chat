"""Executable dialogue domain and actual LangGraph routing tests (no Claude key)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from app.dialogue.workflow import BasicDialogueRunner, LangGraphDialogueRunner
from app.schemas.dialogue import (
    ChangeOperation,
    ConfirmedCondition,
    ConfirmedPreferences,
    DialogueInterpretation,
    DialogueRequest,
)


class FakeInterpreter:
    def __init__(self, data):
        self.data = data
        self.calls = 0

    def interpret(self, request):
        self.calls += 1
        return self.data


def request_with_confirmed() -> DialogueRequest:
    return DialogueRequest(
        message="그 조건을 수정하고 싶어",
        preference_version=3,
        confirmed_preferences=ConfirmedPreferences(
            conditions=[
                ConfirmedCondition(
                    condition_id="cond-intern",
                    polarity="include",
                    text="현장실습",
                )
            ]
        ),
        trace_id="trace-001",
    )


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_propose_add_multiple_changes_without_saving(runner):
    parsed = DialogueInterpretation(
        decision="propose",
        assistant_message="두 조건을 추가할까요?",
        proposed_changes=[
            ChangeOperation(
                operation="add", condition={"polarity": "include", "text": "현장실습"}
            ),
            ChangeOperation(
                operation="add",
                condition={"polarity": "exclude", "strength": "required", "text": "국가장학금 신청 안내"},
            ),
        ],
    )
    fake = FakeInterpreter(parsed)
    result = runner(fake).run(DialogueRequest(
        message="현장실습은 포함하고 국가장학금 신청 안내는 제외해줘",
        preference_version=1,
        trace_id="trace-multi",
    ))
    assert result.decision == "propose"
    assert result.trace_id == "trace-multi"
    assert len(result.proposed_changes) == 2
    assert result.proposed_changes[1].condition.strength == "required"
    assert fake.calls == 1


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_ask_clarification(runner):
    fake = FakeInterpreter(DialogueInterpretation(
        decision="ask",
        assistant_message="어떤 조건을 삭제할까요?",
        clarification="삭제할 조건을 지정해 주세요.",
    ))
    result = runner(fake).run(request_with_confirmed())
    assert result.decision == "ask"
    assert result.proposed_changes == []
    assert result.clarification


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_chat_acknowledgement_is_not_approval(runner):
    fake = FakeInterpreter(DialogueInterpretation(
        decision="no_change",
        assistant_message="저장하려면 변경안의 승인 버튼을 눌러 주세요.",
    ))
    result = runner(fake).run(DialogueRequest(
        message="응",
        preference_version=4,
    ))
    assert result.decision == "no_change"
    assert result.proposed_changes == []


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_unknown_target_id_rejected(runner):
    fake = FakeInterpreter(DialogueInterpretation(
        decision="propose",
        assistant_message="기존 조건을 지울까요?",
        proposed_changes=[
            ChangeOperation(operation="remove", target_condition_id="someone-elses-id")
        ],
    ))
    with pytest.raises(ValueError, match="nonexistent"):
        runner(fake).run(request_with_confirmed())


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_existing_target_update_allowed_as_uncommitted_proposal(runner):
    fake = FakeInterpreter(DialogueInterpretation(
        decision="propose",
        assistant_message="현장실습과 인턴을 포함하도록 바꿀까요?",
        proposed_changes=[ChangeOperation(
            operation="update",
            target_condition_id="cond-intern",
            condition={"polarity": "include", "text": "현장실습 및 인턴"},
        )],
    ))
    original = request_with_confirmed()
    result = runner(fake).run(original)
    assert result.proposed_changes[0].target_condition_id == "cond-intern"
    assert original.confirmed_preferences.conditions[0].text == "현장실습"


def test_malformed_decision_refused_by_pydantic():
    with pytest.raises(ValidationError):
        DialogueInterpretation.model_validate({
            "decision": "propose",
            "assistant_message": "추가할게요",
            "proposed_changes": [],
        })


def test_invalid_change_operation_refused():
    with pytest.raises(ValidationError):
        ChangeOperation(operation="remove", target_condition_id="cond-intern",
                        condition={"polarity": "exclude", "text": "임의 조건"})


def test_extra_user_id_is_not_accepted_by_core_contract():
    with pytest.raises(ValidationError):
        DialogueRequest(message="테스트", preference_version=1, user_id="forged-user")


def test_duplicate_target_operations_rejected():
    fake = FakeInterpreter(DialogueInterpretation(
        decision="propose",
        assistant_message="두 번 수정할까요?",
        proposed_changes=[
            ChangeOperation(operation="remove", target_condition_id="cond-intern"),
            ChangeOperation(operation="remove", target_condition_id="cond-intern"),
        ],
    ))
    with pytest.raises(ValueError, match="more than once"):
        LangGraphDialogueRunner(fake).run(request_with_confirmed())


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_untrusted_constructed_model_instance_is_revalidated(runner):
    # model_construct bypasses normal Pydantic validation. An adapter must not
    # be able to return an already-instantiated object that escapes the boundary.
    invalid = DialogueInterpretation.model_construct(
        decision="no_change", assistant_message="저장 완료",
        proposed_changes=[ChangeOperation(operation="remove", target_condition_id="cond-intern")],
        clarification=None,
    )
    with pytest.raises(ValidationError):
        runner(FakeInterpreter(invalid)).run(request_with_confirmed())


def test_add_rejects_empty_target_id_consistent_with_backend():
    with pytest.raises(ValidationError):
        ChangeOperation(operation="add", target_condition_id="",
                        condition={"polarity": "include", "text": "현장실습"})

def pending_request(message="좋아.", question=None, version=0):
    return DialogueRequest(message=message, preference_version=version, unresolved_question=question,
        pending_proposal={"proposal_id": "p1", "base_preference_version": 0, "operations": [
            {"operation": "add", "condition": {"polarity": "include", "text": "인턴 모집"}}]})


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
@pytest.mark.parametrize("message, expected_button", [("좋아.", "승인"), ("아니요!", "취소")])
def test_pending_short_reply_never_calls_interpreter(runner, message, expected_button):
    fake = FakeInterpreter(None)
    result = runner(fake).run(pending_request(message))
    assert result.decision == "no_change" and not result.proposed_changes
    assert expected_button in result.assistant_message
    assert fake.calls == 0


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
@pytest.mark.parametrize("request_args", [
    {"message": "좋아, 장학금도 추가해줘"}, {"question": "해외 현장실습도 포함할까요?"},
    {"version": 1},
])
def test_new_intent_clarification_and_stale_context_reach_interpreter(runner, request_args):
    fake = FakeInterpreter(DialogueInterpretation(decision="propose", assistant_message="검토해 주세요.",
        proposed_changes=[ChangeOperation(operation="add", condition={"polarity": "include", "text": "장학금"})]))
    result = runner(fake).run(pending_request(**request_args))
    assert result.decision == "propose"
    assert fake.calls == 1


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_identical_pending_proposal_is_not_recreated(runner):
    fake = FakeInterpreter(DialogueInterpretation(decision="propose", assistant_message="검토해 주세요.",
        proposed_changes=[ChangeOperation(operation="add", condition={"polarity": "include", "text": "인턴 모집"})]))
    result = runner(fake).run(pending_request("인턴 모집 공지를 추가해줘"))
    assert result.decision == "no_change" and not result.proposed_changes
    assert fake.calls == 1


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
@pytest.mark.parametrize("message", ["정보 가져와줘", "현장실습 모집 공지를 알려줘", "현장실습 공지 찾아줘"])
def test_notice_lookup_not_a_preference_mutation(runner, message):
    fake = FakeInterpreter(None)
    request = request_with_confirmed().model_copy(update={"message": message})
    result = runner(fake).run(request)
    assert result.decision == "no_change" and not result.proposed_changes
    assert "실제 공지 조회" in result.assistant_message
    assert fake.calls == 0


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_confirmed_duplicate_and_normalized_duplicate_are_blocked(runner):
    fake = FakeInterpreter(DialogueInterpretation(
        decision="propose", assistant_message="검토해 주세요.",
        proposed_changes=[ChangeOperation(operation="add", condition={"polarity":"include", "text":"  현장실습  "})]))
    request = request_with_confirmed().model_copy(update={"message":"현장실습 조건을 다시 추가해줘"})
    result = runner(fake).run(request)
    assert result.decision == "no_change"
    assert not result.proposed_changes
    assert "중복" in result.assistant_message
    assert fake.calls == 1


@pytest.mark.parametrize("runner", [LangGraphDialogueRunner, BasicDialogueRunner])
def test_duplicate_within_new_proposal_is_blocked(runner):
    op = ChangeOperation(operation="add", condition={"polarity":"include", "text":"인턴"})
    fake = FakeInterpreter(DialogueInterpretation(decision="propose", assistant_message="검토해 주세요.",
        proposed_changes=[op, op]))
    result = runner(fake).run(DialogueRequest(message="인턴 조건 추가", preference_version=0))
    assert result.decision == "no_change" and not result.proposed_changes
