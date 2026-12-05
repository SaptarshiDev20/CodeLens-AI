import io
import subprocess
import threading

import pytest
from app.services import static_analyzer

# ==================================================
# TEST HELPERS
# ==================================================

class FakeProcess:
    """Simulate a subprocess.Popen process."""

    def __init__(
        self,
        stdout=b"",
        stderr=b"",
        returncode=0,
        timeout_once=False,
    ):
        self.stdout = io.BytesIO(stdout)
        self.stderr = io.BytesIO(stderr)

        self.final_returncode = returncode
        self.returncode = None
        self.timeout_once = timeout_once
        self.killed = False

    def wait(self, timeout=None):
        if self.timeout_once:
            self.timeout_once = False

            raise subprocess.TimeoutExpired(
                cmd="fake-command",
                timeout=timeout,
            )

        self.returncode = self.final_returncode
        return self.returncode

    def kill(self):
        self.killed = True


class FailingStream:
    """Simulate a subprocess output stream that cannot be read."""

    def read(self, _size=-1):
        raise OSError("Simulated stream failure")

    def close(self):
        pass


def install_fake_process(monkeypatch, process):

    def fake_popen(command, **kwargs):

        assert command == list(
            static_analyzer.ANALYSIS_COMMANDS["Ruff"]
        )

        assert kwargs["shell"] is False
        assert kwargs["stdin"] is subprocess.DEVNULL
        assert kwargs["stdout"] is subprocess.PIPE
        assert kwargs["stderr"] is subprocess.PIPE

        return process

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "Popen",
        fake_popen,
    )


# ==================================================
# 1. RUFF SEVERITY CLASSIFICATION
# ==================================================

@pytest.mark.parametrize(
    ("rule_id", "expected"),
    [
        ("F821", "HIGH"),
        ("F822", "HIGH"),
        ("F823", "HIGH"),
        ("F401", "LOW"),
        ("F841", "LOW"),
        ("I001", "LOW"),
        ("E501", "MEDIUM"),
        ("UNKNOWN", "MEDIUM"),
    ],
)
def test_classify_ruff_severity(rule_id, expected):
    assert static_analyzer.classify_ruff_severity(rule_id) == expected


# ==================================================
# 2. BANDIT SEVERITY NORMALIZATION
# ==================================================

@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("LOW", "LOW"),
        ("MEDIUM", "MEDIUM"),
        ("HIGH", "HIGH"),
        ("unknown", "LOW"),
    ],
)
def test_normalize_bandit_severity(value, expected):
    assert static_analyzer.normalize_bandit_severity(value) == expected


# ==================================================
# 3. SYNTAX ERROR HANDLING
# ==================================================

def test_syntax_error_skips_external_tools(monkeypatch):

    def unexpected_tool_call(*_args, **_kwargs):
        pytest.fail("Ruff and Bandit must be skipped for invalid syntax.")

    monkeypatch.setattr(
        static_analyzer,
        "run_analysis_tool",
        unexpected_tool_call,
    )

    findings = static_analyzer.analyze_python_code(
        "def broken(:\n    pass"
    )

    assert len(findings) == 1
    assert findings[0].tool == "AST"
    assert findings[0].rule_id == "SYNTAX_ERROR"
    assert findings[0].severity == "HIGH"


# ==================================================
# 4. FINDING CONVERSION AND SORTING
# ==================================================

def test_findings_are_mapped_and_sorted(monkeypatch):

    ruff_results = [
        {
            "code": "F401",
            "message": "Unused import.",
            "location": {"row": 5, "column": 1},
        },
        {
            "code": "F821",
            "message": "Undefined name.",
            "location": {"row": 2, "column": 3},
        },
    ]

    bandit_results = {
        "results": [
            {
                "issue_severity": "MEDIUM",
                "test_id": "B101",
                "issue_text": "Possible security issue.",
                "line_number": 3,
                "col_offset": 1,
            }
        ]
    }

    def fake_analysis_tool(tool_name, _working_directory):

        if tool_name == "Ruff":
            return ruff_results

        if tool_name == "Bandit":
            return bandit_results

        raise AssertionError(f"Unexpected tool: {tool_name}")

    monkeypatch.setattr(
        static_analyzer,
        "run_analysis_tool",
        fake_analysis_tool,
    )

    findings = static_analyzer.analyze_python_code(
        "print('hello')"
    )

    assert len(findings) == 3

    assert [
        (finding.tool, finding.rule_id, finding.severity)
        for finding in findings
    ] == [
        ("Ruff", "F821", "HIGH"),
        ("Bandit", "B101", "MEDIUM"),
        ("Ruff", "F401", "LOW"),
    ]


# ==================================================
# 5. SUCCESSFUL SUBPROCESS EXECUTION
# ==================================================

def test_run_analysis_tool_success(monkeypatch, tmp_path):

    process = FakeProcess(
        stdout=b'{"status": "success"}',
    )

    install_fake_process(monkeypatch, process)

    result = static_analyzer.run_analysis_tool(
        "Ruff",
        str(tmp_path),
    )

    assert result == {"status": "success"}


# ==================================================
# 6. SUBPROCESS TIMEOUT
# ==================================================

def test_run_analysis_tool_timeout(monkeypatch, tmp_path):

    process = FakeProcess(timeout_once=True)

    install_fake_process(monkeypatch, process)

    with pytest.raises(RuntimeError, match="timed out"):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )

    assert process.killed is True


# ==================================================
# 7. SUBPROCESS STARTUP FAILURE
# ==================================================

def test_run_analysis_tool_os_error(monkeypatch, tmp_path):

    def fake_popen(*_args, **_kwargs):
        raise OSError("Tool unavailable")

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "Popen",
        fake_popen,
    )

    with pytest.raises(RuntimeError, match="could not be started"):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )


# ==================================================
# 8. INVALID JSON RESPONSE
# ==================================================

def test_run_analysis_tool_invalid_json(monkeypatch, tmp_path):

    process = FakeProcess(
        stdout=b"This is not JSON",
    )

    install_fake_process(monkeypatch, process)

    with pytest.raises(RuntimeError, match="invalid JSON"):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )


# ==================================================
# 9. NON-ZERO SUBPROCESS EXIT
# ==================================================

def test_run_analysis_tool_nonzero_exit(monkeypatch, tmp_path):

    process = FakeProcess(
        returncode=2,
        stderr=b"Tool execution failed",
    )

    install_fake_process(monkeypatch, process)

    with pytest.raises(RuntimeError, match="analysis failed"):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )


# ==================================================
# 10. OUTPUT LIMIT PROTECTION
# ==================================================

def test_run_analysis_tool_output_limit(monkeypatch, tmp_path):

    output = b"x" * (
        static_analyzer.MAX_TOOL_OUTPUT_BYTES + 1
    )

    process = FakeProcess(stdout=output)

    kill_attempted = False

    def fail_kill():
        nonlocal kill_attempted
        kill_attempted = True
        raise OSError("Process already exited")

    # Verify that a termination error does not hide
    # the original output-limit error.
    process.kill = fail_kill

    install_fake_process(monkeypatch, process)

    with pytest.raises(
        RuntimeError,
        match="output limit",
    ):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )

    assert kill_attempted is True


# ==================================================
# 11. STREAM-READING FAILURE
# ==================================================

def test_run_analysis_tool_stream_read_error(
    monkeypatch,
    tmp_path,
):

    process = FakeProcess()

    process.stdout = FailingStream()

    install_fake_process(monkeypatch, process)

    with pytest.raises(
        RuntimeError,
        match="output could not be read",
    ):
        static_analyzer.run_analysis_tool(
            "Ruff",
            str(tmp_path),
        )

    assert process.killed is True


# ==================================================
# 12. REAL RUFF AND BANDIT INTEGRATION
# ==================================================

def test_real_static_analysis_tools():

    findings = static_analyzer.analyze_python_code(
        "import os\nprint('hello')\n"
    )

    assert any(
        finding.tool == "Ruff"
        and finding.rule_id == "F401"
        for finding in findings
    )


# ==================================================
# 13. UNEXPECTED RUFF RESPONSE
# ==================================================

def test_ruff_unexpected_response_type(monkeypatch):

    def fake_analysis_tool(tool_name, _working_directory):

        if tool_name == "Ruff":
            return {}

        pytest.fail(f"Unexpected tool execution: {tool_name}")

    monkeypatch.setattr(
        static_analyzer,
        "run_analysis_tool",
        fake_analysis_tool,
    )

    with pytest.raises(
        TypeError,
        match="Ruff returned an unexpected response",
    ):
        static_analyzer.analyze_python_code("print('Hello')")


# ==================================================
# 14. UNEXPECTED BANDIT RESPONSE
# ==================================================

def test_bandit_unexpected_response_type(monkeypatch):

    def fake_analysis_tool(tool_name, _working_directory):

        if tool_name == "Ruff":
            return []

        if tool_name == "Bandit":
            return []

        pytest.fail(f"Unexpected tool execution: {tool_name}")

    monkeypatch.setattr(
        static_analyzer,
        "run_analysis_tool",
        fake_analysis_tool,
    )

    with pytest.raises(
        TypeError,
        match="Bandit returned an unexpected response",
    ):
        static_analyzer.analyze_python_code("print('Hello')")


# ==================================================
# 15. UNSUPPORTED TOOL REJECTION
# ==================================================

def test_unsupported_analysis_tool_is_rejected(
    monkeypatch,
    tmp_path,
):

    def unexpected_run(*_args, **_kwargs):
        pytest.fail(
            "An unsupported tool must never be executed."
        )

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "Popen",
        unexpected_run,
    )

    with pytest.raises(
        ValueError,
        match="Unsupported analysis tool",
    ):
        static_analyzer.run_analysis_tool(
            "UnknownTool",
            str(tmp_path),
        )


# ==================================================
# 16. CONCURRENCY CAPACITY REJECTION
# ==================================================

def test_analysis_rejected_when_capacity_is_full(monkeypatch):

    semaphore = threading.BoundedSemaphore(1)

    assert semaphore.acquire(blocking=False)

    monkeypatch.setattr(
        static_analyzer,
        "_ANALYSIS_SEMAPHORE",
        semaphore,
    )

    with pytest.raises(
        RuntimeError,
        match="capacity is temporarily exhausted",
    ):
        static_analyzer.analyze_python_code(
            "print('Hello')"
        )

    semaphore.release()


# ==================================================
# 17. CAPACITY RELEASE AFTER SUCCESS
# ==================================================

def test_analysis_releases_capacity_after_success(monkeypatch):

    semaphore = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        static_analyzer,
        "_ANALYSIS_SEMAPHORE",
        semaphore,
    )

    monkeypatch.setattr(
        static_analyzer,
        "_analyze_python_code",
        lambda code: [],
    )

    result = static_analyzer.analyze_python_code(
        "print('Hello')"
    )

    assert result == []

    assert semaphore.acquire(blocking=False)

    semaphore.release()


# ==================================================
# 18. CAPACITY RELEASE AFTER FAILURE
# ==================================================

def test_analysis_releases_capacity_after_failure(monkeypatch):

    semaphore = threading.BoundedSemaphore(1)

    monkeypatch.setattr(
        static_analyzer,
        "_ANALYSIS_SEMAPHORE",
        semaphore,
    )

    def failing_analysis(_code):
        raise RuntimeError("Simulated analyzer failure")

    monkeypatch.setattr(
        static_analyzer,
        "_analyze_python_code",
        failing_analysis,
    )

    with pytest.raises(
        RuntimeError,
        match="Simulated analyzer failure",
    ):
        static_analyzer.analyze_python_code(
            "print('Hello')"
        )

    assert semaphore.acquire(blocking=False)

    semaphore.release()
