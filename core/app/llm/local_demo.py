"""Finite, deterministic dialogue fixture for local HTTP integration tests.

This is NOT a language model or a keyword recommendation engine. It is deliberately
limited to a handful of scripted Korean scenarios and must not be used for users.
"""
from __future__ import annotations

from app.schemas.dialogue import (
    ChangeOperation,
    ConditionDraft,
    ConfirmedCondition,
    DialogueInterpretation,
    DialogueRequest,
    SearchPlan,
)


class LocalDemoInterpreter:
    """No Claude API access, network, user DB or persistence."""

    _ACKS = frozenset({"응", "네", "좋아", "알겠어", "고마워", "안녕"})

    @staticmethod
    def _ask(question: str) -> DialogueInterpretation:
        return DialogueInterpretation(
            decision="ask",
            assistant_message=question,
            clarification=question,
        )

    @staticmethod
    def _choose_target(request: DialogueRequest) -> ConfirmedCondition | None:
        conditions = request.confirmed_preferences.conditions
        matches = [condition for condition in conditions if condition.text in request.message]
        if len(matches) == 1:
            return matches[0]
        if len(matches) == 0 and len(conditions) == 1:
            return conditions[0]
        return None

    def interpret(self, request: DialogueRequest) -> DialogueInterpretation:
        message = request.message.strip()
        if message in self._ACKS:
            return DialogueInterpretation(
                decision="no_change",
                assistant_message="개발용 예시입니다. 채팅 답변만으로 설정은 승인되지 않습니다.",
            )

        if request.notice_search_enabled:
            result = self._fixture_search(request)
            if result is not None:
                return result

        if "삭제" in message or "지워" in message:
            target = self._choose_target(request)
            if target is None:
                return self._ask("어느 확정 조건을 삭제할지 명확하게 지정해 주세요.")
            return DialogueInterpretation(
                decision="propose",
                assistant_message=f"'{target.text}' 조건 삭제를 제안합니다. 실제 반영에는 별도 승인이 필요합니다.",
                proposed_changes=[
                    ChangeOperation(
                        operation="remove",
                        target_condition_id=target.condition_id,
                    )
                ],
            )

        if "수정" in message:
            # A demo must not guess the meaning of a new condition from vague text.
            return self._ask("어느 조건을 어떤 내용으로 수정할지 정확하게 알려 주세요.")

        # Finite local fixture topics, not production language understanding.
        operations: list[ChangeOperation] = []

        if "현장실습" in message:
            if "현장실습 제외" in message:
                return self._ask("현장실습을 포함할지 제외할지 다시 지정해 주세요.")
            operations.append(
                ChangeOperation(
                    operation="add",
                    condition=ConditionDraft(
                        scope="notices", polarity="include",
                        strength="preferred", text="현장실습 모집",
                    ),
                )
            )

        if "국가장학금" in message:
            if "제외" in message or "빼" in message:
                operations.append(
                    ChangeOperation(
                        operation="add",
                        condition=ConditionDraft(
                            scope="notices", polarity="exclude",
                            strength="required", text="국가장학금 신청 안내",
                        ),
                    )
                )
            elif "추가" in message or "포함" in message or "알려" in message:
                operations.append(
                    ChangeOperation(
                        operation="add",
                        condition=ConditionDraft(
                            scope="notices", polarity="include",
                            strength="preferred", text="국가장학금 신청 안내",
                        ),
                    )
                )
        elif "장학금" in message and ("추가" in message or "포함" in message or "알려" in message):
            operations.append(
                ChangeOperation(
                    operation="add",
                    condition=ConditionDraft(
                        scope="notices", polarity="include",
                        strength="preferred", text="장학금 공지",
                    ),
                )
            )

        if "인턴" in message:
            operations.append(
                ChangeOperation(
                    operation="add",
                    condition=ConditionDraft(
                        scope="notices", polarity="include",
                        strength="preferred", text="인턴 모집",
                    ),
                )
            )

        if not operations:
            return self._ask(
                "개발용 Mock은 현장실습·장학금·인턴 예시만 지원합니다. "
                "실제 개인화 판단은 Claude 연결 후 검증해야 합니다."
            )
        return DialogueInterpretation(
            decision="propose",
            assistant_message=(
                "개발용 고정 예시로 조건 변경안을 만들었습니다. "
                "이 응답만으로 어떤 설정도 저장되지 않습니다."
            ),
            proposed_changes=operations,
        )

    @staticmethod
    def _fixture_search(request):
        """Finite synthetic QA path; production uses the structured Claude planner."""
        import re
        from datetime import timedelta
        message = request.message
        ids = request.recent_notice_ids
        if "그중" in message and ids and "대전" in message:
            return DialogueInterpretation(decision="no_change", assistant_message="가상 검색을 좁혀 볼게요.",
                search_plan=SearchPlan(mode="refine",groups=[["대전"]]))
        match = re.search(r"공지 ID ([0-9]+)",message)
        if match and match.group(1) in ids:
            return DialogueInterpretation(decision="no_change",assistant_message="가상 원문을 확인할게요.",
                search_plan=SearchPlan(mode="details",notice_ids=[match.group(1)]))
        if "왜 추천" in message and ids:
            return DialogueInterpretation(decision="no_change",assistant_message="가상 기록을 확인할게요.",
                search_plan=SearchPlan(mode="reason",notice_ids=ids[:1]))
        if "이번 주" in message and request.today_kst:
            start=request.today_kst-timedelta(days=request.today_kst.weekday())
            return DialogueInterpretation(decision="no_change",assistant_message="가상 게시일을 확인할게요.",
                search_plan=SearchPlan(mode="search",posted_from=start,posted_to=request.today_kst))
        if "AI 인턴" in message and "현장실습" in message and "받고 싶" in message:
            return DialogueInterpretation(decision="propose",assistant_message="가상 공지를 조회하고 조건을 제안할게요.",
                search_plan=SearchPlan(mode="search",groups=[["AI","인턴"],["현장실습"]]),
                proposed_changes=[ChangeOperation(operation="add",condition=ConditionDraft(polarity="include",text=t))
                                  for t in ("AI 인턴 모집","현장실습 모집")])
        if message == "최근 필라테스 공지 찾아줘":
            return DialogueInterpretation(decision="no_change", assistant_message="개발용 검색 계획입니다.",
                search_plan=SearchPlan(mode="search",groups=[["필라테스"]]))
        if any(x in message for x in ("찾아줘","찾아 줘","보여줘","알려줘")) and not any(x in message for x in ("추가","설정","앞으로","제외")):
            groups=[["AI","인턴"]] if "AI 인턴" in message else []
            if "현장실습" in message: groups.append(["현장실습"])
            if "장학금" in message: groups.append(["장학금"])
            if groups:
                return DialogueInterpretation(decision="no_change",assistant_message="가상 공지를 조회할게요.",
                    search_plan=SearchPlan(mode="search",groups=groups))
        return None
