import json

import pytest
from pydantic import BaseModel, ValidationError

from src.schemas import CodeArtifact, QAReport, SpecArtifact

SPEC = {
    "feature_name": "Answer",
    "requirements": ["Return an integer."],
    "test_cases": ["Calling answer() returns 42."],
    "interfaces": "answer() -> int",
}
CODE = {
    "implementation_code": "def answer(): return 42",
    "test_code": "from solution import answer",
    "iteration": 1,
}
QA = {
    "tests_passed": True,
    "total_tests": 1,
    "failed_tests": 0,
    "execution_output": "1 passed",
    "review_feedback": [],
    "status": "PASSED",
}


@pytest.mark.parametrize(
    ("model", "data"),
    [(SpecArtifact, SPEC), (CodeArtifact, CODE), (QAReport, QA)],
)
def test_artifact_serialization_round_trip(
    model: type[BaseModel], data: dict[str, object]
) -> None:
    artifact = model.model_validate(data)

    assert artifact.model_dump() == data
    serialized = artifact.model_dump_json()
    assert json.loads(serialized) == data
    assert model.model_validate_json(serialized) == artifact


@pytest.mark.parametrize(
    ("model", "data", "invalid_fields"),
    [
        (SpecArtifact, SPEC, {"requirements": "Return an integer."}),
        (SpecArtifact, SPEC, {"test_cases": [42]}),
        (CodeArtifact, CODE, {"iteration": "1"}),
        (CodeArtifact, CODE, {"implementation_code": 42}),
        (QAReport, QA, {"tests_passed": 1}),
        (QAReport, QA, {"failed_tests": "0"}),
        (QAReport, QA, {"status": "UNKNOWN"}),
    ],
)
def test_artifacts_reject_invalid_values(
    model: type[BaseModel], data: dict[str, object], invalid_fields: dict[str, object]
) -> None:
    with pytest.raises(ValidationError) as error:
        model.model_validate(data | invalid_fields)

    assert error.value.errors()[0]["loc"][0] in invalid_fields


@pytest.mark.parametrize(
    ("model", "data", "required_field"),
    [
        (SpecArtifact, SPEC, "interfaces"),
        (CodeArtifact, CODE, "iteration"),
        (QAReport, QA, "status"),
    ],
)
def test_artifacts_require_declared_fields_and_forbid_extras(
    model: type[BaseModel], data: dict[str, object], required_field: str
) -> None:
    incomplete = data.copy()
    del incomplete[required_field]
    with pytest.raises(ValidationError) as missing:
        model.model_validate(incomplete)
    assert missing.value.errors()[0]["type"] == "missing"

    with pytest.raises(ValidationError) as extra:
        model.model_validate(data | {"unexpected": True})
    assert extra.value.errors()[0]["type"] == "extra_forbidden"
