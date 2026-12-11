import ast
import re

from ..sandbox import run_tests
from ..schemas import CodeArtifact, QAReport, SpecArtifact


def _review_code(filename: str, source: str) -> list[str]:
    try:
        tree = ast.parse(source, filename=filename)
        compile(tree, filename, "exec")
    except SyntaxError as error:
        return [f"{filename}:{error.lineno}: {error.msg}"]

    feedback = []
    for node in ast.walk(tree):
        if (
            filename == "test_solution.py"
            and isinstance(node, ast.Assert)
            and isinstance(node.test, ast.Constant)
        ):
            feedback.append(
                f"{filename}:{node.lineno}: Assert behavior rather than a constant."
            )
        if not isinstance(node, ast.Call):
            continue
        name = node.func.id if isinstance(node.func, ast.Name) else ""
        if name in {"eval", "exec"}:
            feedback.append(f"{filename}:{node.lineno}: Avoid dynamic execution with {name}().")
        if any(
            keyword.arg == "shell"
            and isinstance(keyword.value, ast.Constant)
            and keyword.value.value is True
            for keyword in node.keywords
        ):
            feedback.append(f"{filename}:{node.lineno}: Avoid shell=True.")
    return feedback[:8]


def review_code(
    spec: SpecArtifact, code: CodeArtifact, *, token_bucket_acceptance: bool = False
) -> QAReport:
    feedback = _review_code("solution.py", code.implementation_code)
    feedback.extend(_review_code("test_solution.py", code.test_code))
    result = run_tests(
        code.implementation_code, code.test_code,
        token_bucket_acceptance=token_bucket_acceptance,
    )

    # Parse the last pytest summary, not assertion text from the failure body.
    lines = result.stdout.strip().splitlines()
    summary = lines[-1] if lines else ""
    counts = {
        outcome: int(count)
        for count, outcome in re.findall(
            r"\b(\d+) (passed|failed|skipped|xfailed|xpassed|errors?)\b", summary
        )
    }
    failed = counts.get("failed", 0)
    total = sum(counts.get(outcome, 0) for outcome in (
        "passed", "failed", "skipped", "xfailed", "xpassed",
    ))
    tests_passed = result.exit_code == 0
    if result.timed_out:
        feedback.append(
            "pytest timed out after 10 seconds. First check for sleeps or real-time "
            "waits; use the specified fake clock for timing tests. Then inspect "
            "the tests and implementation for blocked workers or unbounded waits. "
            "In concurrency tests, check "
            "that barriers do not need more participants than available workers "
            "and that every join or wait has a completion path."
        )
    elif result.exit_code == 5:
        feedback.append(f"No tests collected. Add pytest cases for {spec.feature_name[:120]}.")
    elif not tests_passed:
        feedback.append(f"pytest did not pass (exit code: {result.exit_code}).")
    elif not counts.get("passed"):
        feedback.append("No tests passed. Add runnable assertions for the acceptance criteria.")

    output = f"stdout:\n{result.stdout}\nstderr:\n{result.stderr}".strip()
    if len(output) > 6000:
        output = f"{output[:2000]}\n[output truncated]\n{output[-3900:]}"

    return QAReport(
        tests_passed=tests_passed,
        total_tests=total,
        failed_tests=failed,
        execution_output=output,
        review_feedback=feedback,
        status="PASSED" if tests_passed and not feedback else "NEEDS_REVISION",
    )
