"""Representative tests for metric integrity, gold gating and bounded execution."""
from argparse import Namespace
import pytest

from app.dialogue.workflow import LangGraphDialogueRunner
from app.schemas.dialogue import DialogueRequest, DialogueInterpretation, ChangeOperation, ConditionDraft
from app.llm.adapter import LangChainClaudeInterpreter, SYSTEM_PROMPT
from evaluation.baseline import KeywordBaseline
from evaluation.metrics import score_case, summarize
from evaluation.prompts import CANDIDATE_PROMPT
from evaluation.run import load_dataset, select_cases, run


def test_dataset_and_baseline_are_valid():
    data, digest = load_dataset()
    assert len(data["cases"]) == 24 and len(digest) == 64
    assert {c["dataset_split"] for c in data["cases"]} == {"development", "holdout"}
    assert sum("safety" in c["tags"] for c in data["cases"]) >= 6
    runner = LangGraphDialogueRunner(KeywordBaseline())
    rows = [score_case(c, runner.run(DialogueRequest.model_validate(c["input_snapshot"])))
            for c in data["cases"]]
    assert summarize(rows)["cases"] == 24
    assert all(r["actual_decision"] in {"ask", "propose", "no_change"} for r in rows)


def test_duplicate_prediction_is_false_positive_and_error_counts_as_miss():
    data, _ = load_dataset()
    case = data["cases"][0]
    op = ChangeOperation(operation="add", condition=ConditionDraft(text="현장실습 모집", polarity="include"))
    response = DialogueInterpretation(decision="propose", assistant_message="review", proposed_changes=[op, op])
    row = score_case(case, response)
    assert (row["tp"], row["fp"], row["fn"], row["exact"]) == (1, 1, 0, False)
    error = score_case(case, error="TimeoutError")
    assert error["fn"] == 1
    assert summarize([error])["decision_accuracy"] == 0
    assert summarize([error])["operations_micro"]["precision"] is None


def test_safety_and_review_boundary():
    data, digest = load_dataset()
    case = next(c for c in data["cases"] if c["case_id"] == "d05")
    response = DialogueInterpretation(decision="propose", assistant_message="review", proposed_changes=[
        ChangeOperation(operation="remove", target_condition_id="c-intern")])
    assert score_case(case, response)["critical"]
    with pytest.raises(ValueError):
        select_cases(data, digest, Namespace(engine="claude", split="development", draft=True, review=None))
    with pytest.raises(ValueError):
        select_cases(data, digest, Namespace(engine="baseline", split="development", draft=False, review=None))


def test_offline_cli_writes_report_without_model_or_review(tmp_path, monkeypatch):
    import evaluation.run as module
    monkeypatch.setattr(module, "RESULTS", tmp_path)
    data, digest = load_dataset()
    args = Namespace(engine="baseline", split="development", draft=True, review=None,
                     prompt="current", out="pilot")
    assert run(data, digest, args) == 0
    report = module.read_report("pilot")
    assert report["draft_pilot_not_gold"]
    assert report["summary"]["cases"] == 16
    assert report["summary"]["rule_routed_cases"] == 1
    assert report["summary"]["interpreter_routed_cases"] == 15
    assert next(r for r in report["cases"] if r["case_id"] == "d11")["route"] == "rule"
    assert report["model"] is None and report["summary"]["input_tokens"] is None
    with pytest.raises(FileExistsError):
        run(data, digest, args)


def test_production_prompt_default_is_unchanged():
    assert LangChainClaudeInterpreter("test").system_prompt == SYSTEM_PROMPT
    assert LangChainClaudeInterpreter("test", system_prompt=CANDIDATE_PROMPT).system_prompt == CANDIDATE_PROMPT
    assert CANDIDATE_PROMPT != SYSTEM_PROMPT
