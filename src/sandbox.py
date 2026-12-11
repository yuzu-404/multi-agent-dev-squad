"""Run generated tests in a temporary working directory, not a security sandbox.

The child gets a fresh cwd and an allowlisted environment, and pytest plugin
autoload and conftest discovery are disabled. Code still runs with the current
user's filesystem and network permissions. The timeout covers the direct
pytest process, not any descendants. Do not run untrusted code with this runner.
"""

import os
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory


TOKEN_BUCKET_ACCEPTANCE = """from concurrent.futures import ThreadPoolExecutor

from solution import TokenBucket


class FakeClock:
    def __init__(self):
        self.microseconds = 0

    def __call__(self):
        return self.microseconds

    def advance(self, microseconds):
        self.microseconds += microseconds


def test_proportional_refill():
    clock = FakeClock()
    bucket = TokenBucket(capacity=5, refill_rate=1, clock=clock)
    assert bucket.try_consume(5) is True
    clock.advance(3_000_000)
    assert bucket.try_consume(4) is False
    assert bucket.try_consume(3) is True
    assert bucket.try_consume(1) is False


def test_fractional_refill():
    clock = FakeClock()
    bucket = TokenBucket(capacity=5, refill_rate=1, clock=clock)
    assert bucket.try_consume(5) is True
    clock.advance(500_000)
    assert bucket.try_consume() is False
    clock.advance(500_000)
    assert bucket.try_consume() is True


def test_capacity_cap():
    clock = FakeClock()
    bucket = TokenBucket(capacity=5, refill_rate=1, clock=clock)
    assert bucket.try_consume(5) is True
    clock.advance(10_000_000)
    assert bucket.try_consume(5) is True
    assert bucket.try_consume(1) is False


def test_concurrent_one_token_requests():
    bucket = TokenBucket(capacity=10, refill_rate=1, clock=FakeClock())
    with ThreadPoolExecutor(max_workers=10) as pool:
        results = list(pool.map(bucket.try_consume, [1] * 100))
    successes = sum(result is True for result in results)
    assert successes == 10
"""


@dataclass(frozen=True)
class SandboxResult:
    stdout: str
    stderr: str
    exit_code: int | None
    timed_out: bool = False


def run_tests(
    implementation_code: str, test_code: str, *, token_bucket_acceptance: bool = False
) -> SandboxResult:
    with TemporaryDirectory(prefix="squad-qa-") as temporary_dir:
        root = Path(temporary_dir)
        (root / "solution.py").write_text(implementation_code, encoding="utf-8")
        (root / "test_solution.py").write_text(test_code, encoding="utf-8")
        test_files = ["test_solution.py"]
        if token_bucket_acceptance:
            acceptance_file = "test_token_bucket_acceptance.py"
            (root / acceptance_file).write_text(TOKEN_BUCKET_ACCEPTANCE, encoding="utf-8")
            test_files.insert(0, acceptance_file)
        env = {"PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1", "TMPDIR": temporary_dir}
        if sys.platform == "win32" and "SystemRoot" in os.environ:
            env["SystemRoot"] = os.environ["SystemRoot"]

        try:
            completed = subprocess.run(
                [
                    sys.executable, "-I", "-m", "pytest", "-q", "--color=no",
                    "-c", os.devnull, "--noconftest", *test_files,
                ],
                cwd=root,
                env=env,
                shell=False,
                capture_output=True,
                encoding="utf-8",
                errors="replace",
                timeout=10,
            )
        except subprocess.TimeoutExpired as error:
            # TimeoutExpired carries bytes even when subprocess.run uses text.
            return SandboxResult(
                (error.stdout or b"").decode("utf-8", errors="replace"),
                (error.stderr or b"").decode("utf-8", errors="replace"),
                exit_code=None,
                timed_out=True,
            )
        except OSError as error:
            return SandboxResult("", f"Could not start pytest: {error}", None)

        return SandboxResult(completed.stdout, completed.stderr, completed.returncode)
