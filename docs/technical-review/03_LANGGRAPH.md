# LangGraph: 공유 상태와 실행 흐름
[workflow.py](../../core/app/dialogue/workflow.py) 실제 구조.
State schema인 DialogueState는 request, parsed, response를 정의한다. 실행마다 별도의 상태가 존재한다.
State는 작업자들이 공유하는 화이트보드에 비유할 수 있고, LangGraph는 작업 순서와 반환값 반영을 관리하는 관리자이다.
builder = StateGraph(DialogueState)는 설계, add_node는 함수 등록, add_edge는 고정 순서,
add_conditional_edges는 조건 분기, compile은 실행 그래프 생성, invoke는 실제 실행이다.
![대화 그래프](../figures/dialogue-workflow.svg)

PR #24 전: START → analyze → output_guard → 응답.
후: START → state_router; parsed가 있으면 output_guard, 없으면 analyze → output_guard.
Router와 analyze 모두 parsed를 만들 수 있으므로 parsed 존재만으로 analyze 실행 여부를 판정할 수 없다.
[라우터 코드](../../core/app/dialogue/state_router.py)는 유효 대기 제안과 질문 부재 및 전체 메시지 긍정/부정 일치로
LLM 호출을 생략한다. 복합 요청은 모델로 전달. 중복 제안은 정확한 연산 비교로 막는다.
BasicDialogueRunner도 같은 규칙과 검증을 사용한다. 단순 if문으로 구현 가능하므로 LangGraph는 필수가 아니며
도입 이유는 명시적인 상태/흐름 관리와 향후 확장이다. 유지보수 비용 개선이나 프레임워크 단독 정확도 개선은 미측정.
현재 checkpointer 미사용: 중단된 요청의 영속 복구, graph interrupt/resume 없음. 실제 승인과 저장은 Backend 책임.
[PR #24](https://github.com/HaksaPick/haksapick-chat/pull/24), [모듈화 설계](../B_MODULE_ARCHITECTURE.md), [평가](../B_DIALOGUE_EVALUATION_RESULT.md).


## 대화와 Backend 승인 경계

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="../figures/visual-explainers/rendered/dialogue-dark.svg">
  <img alt="대화 아키텍처" src="../figures/visual-explainers/rendered/dialogue-light.svg" width="100%">
</picture>
