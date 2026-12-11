import os
import sys
from dataclasses import dataclass, field
from pathlib import Path

import streamlit as st

# The Streamlit CLI adds the entry point's directory, not the repository root.
repository_root = str(Path(__file__).resolve().parent.parent)
if repository_root not in sys.path:
    sys.path.insert(0, repository_root)

from src.orchestrator import MAX_ATTEMPTS, build_graph
from src.schemas import CodeArtifact, QAReport, SpecArtifact

TOKEN_BUCKET_REQUEST = """Build a thread-safe TokenBucket rate limiter in solution.py.
Expose TokenBucket(capacity, refill_rate, clock) and try_consume(tokens=1) -> bool.
In tests, use a fake monotonic clock that starts at 0 and returns integer
microseconds. Advance it explicitly (e.g. add 3_000_000 for 3 seconds); do not
use wall-clock time or sleeps. Start full, limit bursts to capacity, refill
proportionally to elapsed time at refill_rate tokens per second, and cap refills
at capacity.
Synchronize refill and consumption so concurrent callers cannot overspend.
Use a fresh bucket for each test that starts by spending from a full bucket.
After draining the bucket, further consumption fails until enough tokens refill.
Use capacity 5 and refill rate 1 token per second for these independent cases.
Verify refill and capacity using try_consume only, not internal token attributes.
- Proportional refill: drain a fresh bucket with try_consume(5). Advance
  3_000_000 microseconds. With no further clock advances, verify in order that
  try_consume(4) is False, try_consume(3) is True, and try_consume(1) is False.
- Fractional refill: drain a fresh bucket. Advance 500_000 microseconds and
  verify try_consume() is False. Advance another 500_000 and verify
  try_consume() is True. Preserve refill credit even when a request fails.
- Capacity cap: drain a separate fresh bucket with try_consume(5). Advance its
  clock by 10_000_000 microseconds, then verify try_consume(5) is True and
  try_consume(1) is False without another clock advance.
- Concurrency: with a fixed fake clock and a full capacity-10 bucket, submit
  a finite batch of 100 concurrent try_consume(1) calls without worker barriers
  or sleeps and assert exactly 10 True return values."""

STAGES = {"spec": "Spec", "coder": "Coder", "reviewer": "QA"}
OUTCOMES = {
    "PASSED": "CONVERGED (ALL TESTS PASS)",
    "MAX_CYCLES_EXCEEDED": "TERMINATED (MAX CYCLES)",
}


@dataclass
class Attempt:
    code: CodeArtifact
    qa: QAReport | None = None


@dataclass
class RunView:
    timeline: list[str] = field(default_factory=list)
    spec: SpecArtifact | None = None
    attempts: list[Attempt] = field(default_factory=list)
    iteration: int = 1
    status: str = "IN PROGRESS"
    error: bool = False


def _redact(value: str) -> str:
    key = os.getenv("OPENAI_API_KEY")
    return value.replace(key, "[redacted]") if key else value


def _show_items(items: list[str]) -> None:
    st.text(_redact("\n".join(f"• {item}" for item in items)) if items else "None.")


def _show_run(run: RunView) -> None:
    st.subheader(f"Iteration {run.iteration} / {MAX_ATTEMPTS}")
    if run.error:
        st.error(
            "Unexpected run error. Check model configuration and, for the bug demo, "
            "that the implementation defines TokenBucket.try_consume."
        )
    elif run.status == OUTCOMES["PASSED"]:
        st.success(run.status)
    elif run.status == OUTCOMES["MAX_CYCLES_EXCEEDED"]:
        st.warning(run.status)
    else:
        st.info(run.status)

    st.subheader("Live timeline")
    for event in run.timeline:
        st.text(event)

    st.subheader("Spec Board")
    if run.spec is not None:
        st.text(_redact(run.spec.feature_name))
        st.markdown("**Requirements**")
        _show_items(run.spec.requirements)
        st.markdown("**Interfaces**")
        st.text(_redact(run.spec.interfaces))
        st.markdown("**Acceptance criteria**")
        _show_items(run.spec.test_cases)

    st.subheader("Coder Terminal")
    st.subheader("QA Console")
    for attempt in reversed(run.attempts):
        report = attempt.qa
        status = report.status.replace("_", " ") if report else "AWAITING QA"
        with st.expander(
            f"Attempt {attempt.code.iteration} — {status}",
            expanded=attempt.code.iteration == run.iteration,
        ):
            solution, tests, qa = st.tabs(["solution.py", "test_solution.py", "QA Console"])
            with solution:
                st.code(_redact(attempt.code.implementation_code), language="python")
            with tests:
                st.code(_redact(attempt.code.test_code), language="python")
            with qa:
                if report is not None:
                    st.caption(f"{report.failed_tests} failed / {report.total_tests} reported")
                    st.code(_redact(report.execution_output), language="text")
                    _show_items(report.review_feedback)


def main() -> None:
    st.set_page_config(page_title="Development Squad", layout="wide")
    st.title("Development Squad")
    st.subheader("Product Request")
    st.session_state.setdefault("product_request", TOKEN_BUCKET_REQUEST)
    st.button(
        "Load Token Bucket example",
        on_click=lambda: st.session_state.update(product_request=TOKEN_BUCKET_REQUEST),
    )
    request = st.text_area("Feature request", key="product_request", height=235).strip()
    is_demo = request == TOKEN_BUCKET_REQUEST
    inject = st.toggle("Inject a first-attempt bug", disabled=not is_demo)
    st.caption("Token Bucket example only: attempt 1 approves every request without checking tokens.")
    st.caption(
        "Generated code has your filesystem and network permissions. "
        "The runner uses a temporary directory and restricted environment; "
        "the timeout covers only the direct pytest process."
    )

    start = st.button("Run Squad", disabled=not request, type="primary")
    display = st.empty()
    if not start:
        if "squad_run" in st.session_state:
            with display.container():
                _show_run(st.session_state.squad_run)
        return

    run = RunView()
    st.session_state.squad_run = run
    with display.container():
        _show_run(run)
    try:
        graph = build_graph(
            inject_token_bucket_bug=inject and is_demo,
            token_bucket_acceptance=is_demo,
        )
        for event in graph.stream(
            {"feature_request": request}, stream_mode=["tasks", "updates"], version="v2"
        ):
            if event["type"] == "tasks":
                task = event["data"]
                if "input" not in task:
                    continue
                node = task["name"]
                if node == "coder":
                    run.iteration = len(run.attempts) + 1
                label = STAGES[node]
                if node != "spec":
                    label = f"{label} · attempt {run.iteration}"
                run.timeline.append(f"{label} — running")
            elif event["type"] == "updates":
                updates = event["data"]
                if "spec" in updates:
                    run.spec = updates["spec"]["spec"]
                elif "coder" in updates:
                    run.attempts.append(Attempt(updates["coder"]["code"]))
                elif "reviewer" in updates:
                    report: QAReport = updates["reviewer"]["qa"]
                    run.attempts[-1].qa = report
                    run.status = OUTCOMES.get(report.status, "IN PROGRESS")
                else:
                    continue
                run.timeline[-1] = run.timeline[-1].removesuffix("running") + "complete"
            else:
                continue
            with display.container():
                _show_run(run)
    except Exception:
        # Provider and framework exceptions can contain sensitive request details.
        run.error = True
        with display.container():
            _show_run(run)


if __name__ == "__main__":
    main()
