import subprocess
from unittest.mock import Mock

import pytest

from src import sandbox

IMPLEMENTATION = "def answer(): return 42\n"


def test_passing_run_uses_fresh_directory_without_api_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "dummy-test-key")
    run = Mock(wraps=subprocess.run)
    monkeypatch.setattr(sandbox.subprocess, "run", run)
    tests = """
import os
from pathlib import Path
from solution import answer


def test_answer():
    assert answer() == 42
    assert Path.cwd().joinpath("solution.py").is_file()
    assert Path.cwd().joinpath("test_solution.py").is_file()
    assert "OPENAI_API_KEY" not in os.environ
"""

    first = sandbox.run_tests(IMPLEMENTATION, tests)
    second = sandbox.run_tests(IMPLEMENTATION, tests)

    for result in (first, second):
        assert result.exit_code == 0, result.stdout + result.stderr
        assert not result.timed_out
        assert "1 passed" in result.stdout
    directories = [call.kwargs["cwd"] for call in run.call_args_list]
    assert len(directories) == 2
    assert directories[0] != directories[1]
    assert all(not directory.exists() for directory in directories)


def test_failure_captures_assertion_and_traceback() -> None:
    tests = """
import sys
from solution import answer


def test_wrong_answer():
    print("diagnostic from stderr", file=sys.stderr)
    assert answer() == 43
"""

    result = sandbox.run_tests(IMPLEMENTATION, tests)

    assert result.exit_code == 1, result.stdout + result.stderr
    assert not result.timed_out
    assert "test_solution.py:" in result.stdout
    assert "AssertionError" in result.stdout
    assert "assert 42 == 43" in result.stdout
    assert "diagnostic from stderr" in result.stdout


def test_infinite_loop_times_out() -> None:
    tests = """
def test_never_finishes():
    while True:
        pass
"""

    result = sandbox.run_tests(IMPLEMENTATION, tests)

    assert result.timed_out
    assert result.exit_code is None
