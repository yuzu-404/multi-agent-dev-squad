import json
from unittest.mock import Mock, call

import pytest

from src import orchestrator
from src.app import TOKEN_BUCKET_REQUEST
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


def test_token_bucket_handoff_preserves_default_after_missing_argument_failure() -> None:
    generated_spec = SpecArtifact(
        feature_name="Token Bucket",
        requirements=["Refill in microseconds."],
        test_cases=["Consume one token with no argument."],
        interfaces="TokenBucket.try_consume(self, tokens: int) -> bool",
    )
    corrected_source = """from threading import Lock

class TokenBucket:
    def __init__(self, capacity, refill_rate, clock):
        self.capacity = self.credit = capacity * 1_000_000
        self.rate = refill_rate
        self.clock = clock
        self.last = clock()
        self.lock = Lock()

    def try_consume(self, tokens: int = 1) -> bool:
        with self.lock:
            now = self.clock()
            self.credit = min(self.capacity, self.credit + (now - self.last) * self.rate)
            self.last = now
            cost = tokens * 1_000_000
            if self.credit < cost:
                return False
            self.credit -= cost
            return True
"""
    corrected = CodeArtifact(
        implementation_code=corrected_source,
        test_code="""from solution import TokenBucket

def test_consume_explicit_amount():
    assert TokenBucket(5, 1, lambda: 0).try_consume(1) is True
""",
        iteration=2,
    )
    missing_default = corrected.model_copy(update={
        "implementation_code": corrected_source.replace("tokens: int = 1", "tokens: int"),
        "iteration": 1,
    })
    model = Mock()
    writer = model.with_structured_output.return_value.invoke
    writer.side_effect = [generated_spec, missing_default, corrected]

    result = orchestrator.build_graph(model=model, token_bucket_acceptance=True).invoke(
        {"feature_request": TOKEN_BUCKET_REQUEST}
    )

    assert writer.call_count == 3
    initial, retry = [
        json.loads(request.args[0][1][1]) for request in writer.call_args_list[1:]
    ]
    failure = retry["latest_qa"]
    assert failure["status"] == "NEEDS_REVISION"
    assert (failure["failed_tests"], failure["total_tests"]) == (1, 5)
    assert "test_token_bucket_acceptance.py::test_fractional_refill" in failure["execution_output"]
    assert "TypeError: TokenBucket.try_consume() missing 1 required positional argument" in (
        failure["execution_output"]
    )
    expected_signature = "try_consume(self, tokens: int = 1) -> bool"
    assert expected_signature in initial["spec"]["interfaces"]
    assert retry["spec"] == initial["spec"]
    assert initial["spec"]["requirements"] == generated_spec.requirements
    assert result["code"].iteration == 2
    assert result["qa"].status == "PASSED"
    assert result["qa"].total_tests == 5
