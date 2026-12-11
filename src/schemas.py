from typing import Literal

from pydantic import BaseModel, ConfigDict


class SpecArtifact(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    feature_name: str
    requirements: list[str]
    test_cases: list[str]
    interfaces: str


class CodeArtifact(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    implementation_code: str
    test_code: str
    iteration: int


class QAReport(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")

    tests_passed: bool
    total_tests: int
    failed_tests: int
    execution_output: str
    review_feedback: list[str]
    status: Literal["PASSED", "NEEDS_REVISION", "MAX_CYCLES_EXCEEDED"]
