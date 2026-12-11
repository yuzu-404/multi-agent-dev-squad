# Multi-Agent Dev Squad

AD 331 Week 7 project. Enter a feature request in Streamlit and follow three agents as they write a specification, generate Python code and tests, and run pytest. LangGraph stops when QA approves the result or after four total attempts.

[Open the deployed Streamlit app](https://multi-agent-dev-squad.streamlit.app/)

## Architecture

```mermaid
flowchart TD
    User["Feature request"] --> Spec["Spec Agent"]
    Spec -->|SpecArtifact| Coder["Coder Agent"]
    Coder -->|CodeArtifact| Runner["Pytest subprocess"]
    Runner -->|Exit code and output| QA["Reviewer / QA Agent"]
    QA -->|QAReport| Gate{"QA decision"}
    Gate -->|Pass| Done["Final code and test results"]
    Gate -->|Revise and attempts remain| Coder
    Gate -->|Fourth attempt fails| Stop["Final diagnostics"]
```

| Agent | Input and output |
| --- | --- |
| Product Spec | Reads the feature request and produces `SpecArtifact` with the feature name, requirements, interface, and acceptance test cases. |
| Coder | Reads the spec and produces `CodeArtifact` with the Python implementation, pytest source, and attempt number. |
| Reviewer / QA | Reads the spec and current code, runs pytest, and produces `QAReport` with pass status, test counts, execution output, review feedback, and the decision. |

The agents pass Pydantic artifacts. On a retry, the Coder receives the spec, the previous code, and the latest bounded QA report. The UI retains attempt history so you can inspect earlier failures. That history stays out of the retry prompt.

The QA test verdict comes from the actual pytest exit code. A review finding can also require revision. The graph uses `PASSED`, `NEEDS_REVISION`, and `MAX_CYCLES_EXCEEDED` to decide whether to finish or retry.

## Run locally

Use Python 3.11 and uv. Copy `.env.example` to `.env` and set `OPENAI_API_KEY` there for live model calls.

```bash
uv sync --locked --python 3.11
cp -n .env.example .env
uv run python -m streamlit run src/app.py
```

Run the project tests from the repository root. The tests use local fixtures and mocks and run without an OpenAI key.

```bash
uv run pytest -v
```

The latest project test run reported **19 passed**. The suite checks subprocess execution and timeout, artifact validation, and the orchestration exit conditions.

## Token Bucket demo

Load the built-in **Token Bucket** request, enable **Inject a first-attempt bug**, and click **Run Squad**. The first implementation approves every request. At a fixed clock, the concurrency test expects 10 of 100 requests to succeed. The injected attempt approves all 100, so pytest reports the failure and QA sends it back to the Coder.

QA runs the generated tests alongside fixed tests for proportional refill, fractional refill, the capacity cap, and concurrent requests. Open an attempt's **QA Console** to see the actual output. In the verified hosted run, attempt 1 failed all eight tests and attempt 2 passed all eight.

## Runner boundaries

The runner creates a fresh temporary working directory for the generated implementation and tests. It starts pytest with an argument list and `shell=False`, captures stdout, stderr, and the exit code, and applies a 10-second timeout to the direct pytest process. The child environment excludes `OPENAI_API_KEY`.

The generated Python still has the app process's filesystem and network permissions. The temporary directory separates working files, and the timeout covers only the direct pytest process. The hosted app is intended for trusted reviewers.

## AI audit

I used Codex in VS Code to draft the agents and workflow. I verified the retry limit and checked that the test verdict comes from pytest. I also reviewed the Token Bucket output. A generated refill test started with a full bucket when it needed to start empty, and a separate check found that the implementation discarded fractional refill credit. The fixed tests now verify both cases using a controllable clock. The hosted follow-up also added a regression check to keep `try_consume(tokens=1)` in the Coder's input on retries. See the [AI prompt log](ai_prompt_log.md) for the initial prompt and audit results.

## Deployment

The app runs on Streamlit Community Cloud with branch `master`, Python 3.11, and entry point `src/app.py`. Use the committed `pyproject.toml` and `uv.lock`. Set `OPENAI_API_KEY` in the app's Secrets settings.
