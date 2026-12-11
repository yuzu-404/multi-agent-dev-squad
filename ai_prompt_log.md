## Step 2 — Initial AI Draft

**Tool used:** Codex in VS Code

### Initial build prompt

````text
Build the initial draft for my AD 331 Week 7 assignment,
“3-Agent Collaborative Software Development Squad & Iterative QA Convergence.”

Use the existing Python 3.11 project and installed dependencies. Edit the
existing files under src/. Use LangGraph for orchestration and OpenAI
structured outputs for the Spec and Coder agents.

1. src/schemas.py
Create strict Pydantic models with these fields:
- SpecArtifact: feature_name (str), requirements (list[str]),
  test_cases (list[str]), interfaces (str).
- CodeArtifact: implementation_code (str), test_code (str), iteration (int).
- QAReport: tests_passed (bool), total_tests (int), failed_tests (int),
  execution_output (str), review_feedback (list[str]), and status
  ("PASSED", "NEEDS_REVISION", or "MAX_CYCLES_EXCEEDED").

2. src/agents/
- spec_agent.py: Convert the user's feature request into a SpecArtifact.
  Include interfaces, acceptance criteria, and testable edge cases.
- coder_agent.py: Generate the contents of solution.py and test_solution.py
  as a CodeArtifact. On retries, provide only the SpecArtifact, the most
  recent CodeArtifact, and the latest QAReport with bounded diagnostics.
  Set the iteration number from the orchestrator.
- reviewer_agent.py: Run the sandbox and produce a QAReport. Inspect the
  code for syntax and obvious logic or security issues. Set tests_passed
  directly from the actual pytest exit code. Treat timeout and zero
  collected tests as unsuccessful runs. Include useful failure details
  in the report so the coder can act on them.

3. src/sandbox.py
Write solution.py and test_solution.py into a fresh temporary directory.
Run pytest with an argument list, shell=False, a 10-second timeout,
and captured stdout, stderr, and exit code. Keep API keys and other
secrets out of the child environment. Handle timeouts explicitly.
Describe the actual isolation guarantees of the runner accurately.

4. src/orchestrator.py
Implement Spec → Coder → Reviewer/QA in LangGraph. Call Spec once.
Stop when QA reports PASSED. If QA requests revisions, retry with the
latest artifacts. On an unsuccessful fourth attempt, return
MAX_CYCLES_EXCEEDED with the final diagnostics. Four attempts includes
the first attempt. Pass typed artifacts between agents and keep
cumulative chat history out of their prompts.

Keep the baseline small, readable, and typed. Reuse existing dependencies
and keep the model name configurable. Leave src/app.py and the project's
tests/ placeholders for their assigned steps. The Coder Agent still
generates test_solution.py as part of its output.

After editing, summarize the files changed and check that the new Python
files compile. Report only checks actually run and their results.
````

### What Codex built

Codex created three agents, typed handoffs, and a LangGraph workflow that
runs pytest and retries up to four times. I verified that the project
compiled and that the pytest subprocess did not inherit the API key.

## Step 3 — Audit

- **Runner:** Verified a temporary working directory, `shell=False`, a
  10-second timeout, and captured pytest output and exit codes.
- **Retries:** Verified that the Coder receives the spec, previous code,
  and latest QA report. Mocked runs stopped after one passing attempt or
  four failing attempts.
- **Typing:** Fixed six Pylance diagnostics by checking for required
  artifacts at each graph stage. The same offline checks passed again.

The temporary directory gives each run its own workspace. The generated
code still has the current user's filesystem and network permissions,
and the timeout covers the direct pytest process.

## Step 4 — Token Bucket demo

I reviewed the Token Bucket tests and found two issues worth showing:

1. A generated test expected a partially refilled bucket but started
   with a full one. I corrected the setup, clock units, and refill rate.
   The same implementation went from 5 passing tests to 6.
2. A separate test found that the implementation discarded partial
   tokens. I added a fixed check that two half-second advances at one
   token per second add up to one token. QA runs that check alongside
   the Coder's tests.

### Live verification

- **Merge Intervals:** 5 tests passed on the first attempt.
- **Token Bucket:** The injected bug approved all 100 requests when only
  10 should have succeeded. Pytest reported 8 failures, and QA sent the
  failure to the Coder. The retry passed all 8 tests, and the app showed
  **CONVERGED** at attempt 2 of 4.
