from unittest.mock import Mock, call

import pytest

from src import orchestrator
from src.schemas import CodeArtifact, QAReport, SpecArtifact

REQUEST = "Write answer() to return 42."
SPEC = SpecArtifact(
    feature_name="Answer",
    requirements=["Return 42."],
    test_cases=["Calling answer() returns 42."],
    interfaces="answer() -> int",
)


def _code(iteration: int) -> CodeArtifact:
    return CodeArtifact(
        implementation_code=f"def answer(): return 42  # attempt {iteration}",
        test_code="from solution import answer\ndef test_answer():\n    assert answer() == 42",
        iteration=iteration,
    )


def test_first_attempt_success_stops_immediately(monkeypatch: pytest.MonkeyPatch) -> None:
    model = Mock()
    code = _code(1)
    report = QAReport(
        tests_passed=True,
        total_tests=1,
        failed_tests=0,
        execution_output="1 passed",
        review_feedback=[],
        status="PASSED",
    )
    spec_agent = Mock(return_value=SPEC)
    coder = Mock(return_value=code)
    reviewer = Mock(return_value=report)
    monkeypatch.setattr(orchestrator, "write_spec", spec_agent)
    monkeypatch.setattr(orchestrator, "write_code", coder)
    monkeypatch.setattr(orchestrator, "review_code", reviewer)

    result = orchestrator.run_squad(REQUEST, model=model)

    spec_agent.assert_called_once_with(model, REQUEST)
    coder.assert_called_once_with(model, SPEC, 1, None, None, acceptance_reference=None)
    reviewer.assert_called_once_with(SPEC, code, token_bucket_acceptance=False)
    assert result["spec"] == SPEC
    assert result["code"] == code
    assert result["qa"] == report


def test_persistent_failure_stops_at_four_and_keeps_final_diagnostics(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    model = Mock()
    artifacts = [_code(attempt) for attempt in range(1, 5)]
    reports = [
        QAReport(
            tests_passed=False,
            total_tests=1,
            failed_tests=1,
            execution_output=f"Attempt {attempt}: AssertionError",
            review_feedback=[f"Fix failure from attempt {attempt}."],
            status="NEEDS_REVISION",
        )
        for attempt in range(1, 5)
    ]
    spec_agent = Mock(return_value=SPEC)
    coder = Mock(side_effect=artifacts)
    reviewer = Mock(side_effect=reports)
    monkeypatch.setattr(orchestrator, "write_spec", spec_agent)
    monkeypatch.setattr(orchestrator, "write_code", coder)
    monkeypatch.setattr(orchestrator, "review_code", reviewer)

    result = orchestrator.run_squad(REQUEST, model=model)

    spec_agent.assert_called_once_with(model, REQUEST)
    assert coder.call_args_list == [
        call(model, SPEC, 1, None, None, acceptance_reference=None),
        call(model, SPEC, 2, artifacts[0], reports[0], acceptance_reference=None),
        call(model, SPEC, 3, artifacts[1], reports[1], acceptance_reference=None),
        call(model, SPEC, 4, artifacts[2], reports[2], acceptance_reference=None),
    ]
    assert reviewer.call_args_list == [
        call(SPEC, code, token_bucket_acceptance=False) for code in artifacts
    ]
    assert result["code"] == artifacts[3]
    assert result["qa"] == reports[3].model_copy(update={"status": "MAX_CYCLES_EXCEEDED"})
