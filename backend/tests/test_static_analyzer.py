import subprocess

import pytest

from app.services import static_analyzer


# --------------------------------------------------
# 1. Test Ruff severity classification
# --------------------------------------------------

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


# --------------------------------------------------
# 2. Test Bandit severity normalization
# --------------------------------------------------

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


# --------------------------------------------------
# 3. Test syntax error handling
# --------------------------------------------------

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


# --------------------------------------------------
# 4. Test finding conversion and sorting
# --------------------------------------------------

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

    def fake_analysis_tool(_command, _working_directory, tool_name):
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


# --------------------------------------------------
# 5. Test successful external tool execution
# --------------------------------------------------

def test_run_analysis_tool_success(monkeypatch, tmp_path):

    def fake_run(*args, **_kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout='{"status": "success"}',
            stderr="",
        )

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "run",
        fake_run,
    )

    result = static_analyzer.run_analysis_tool(
        ["fake-tool"],
        str(tmp_path),
        "TestTool",
    )

    assert result == {"status": "success"}


# --------------------------------------------------
# 6. Test tool timeout
# --------------------------------------------------

def test_run_analysis_tool_timeout(monkeypatch, tmp_path):

    def fake_run(*args, **_kwargs):
        raise subprocess.TimeoutExpired(
            cmd=args[0],
            timeout=10,
        )

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "run",
        fake_run,
    )

    with pytest.raises(RuntimeError, match="timed out"):
        static_analyzer.run_analysis_tool(
            ["fake-tool"],
            str(tmp_path),
            "TestTool",
        )


# --------------------------------------------------
# 7. Test tool startup failure
# --------------------------------------------------

def test_run_analysis_tool_os_error(monkeypatch, tmp_path):

    def fake_run(*_args, **_kwargs):
        raise OSError("Tool unavailable")

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "run",
        fake_run,
    )

    with pytest.raises(RuntimeError, match="could not be started"):
        static_analyzer.run_analysis_tool(
            ["fake-tool"],
            str(tmp_path),
            "TestTool",
        )


# --------------------------------------------------
# 8. Test invalid JSON from external tool
# --------------------------------------------------

def test_run_analysis_tool_invalid_json(monkeypatch, tmp_path):

    def fake_run(*args, **_kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=0,
            stdout="This is not JSON",
            stderr="",
        )

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "run",
        fake_run,
    )

    with pytest.raises(RuntimeError, match="invalid JSON"):
        static_analyzer.run_analysis_tool(
            ["fake-tool"],
            str(tmp_path),
            "TestTool",
        )


# --------------------------------------------------
# 9. Test external tool non-zero failure
# --------------------------------------------------

def test_run_analysis_tool_nonzero_exit(monkeypatch, tmp_path):

    def fake_run(*args, **_kwargs):
        return subprocess.CompletedProcess(
            args=args[0],
            returncode=2,
            stdout="",
            stderr="Tool execution failed",
        )

    monkeypatch.setattr(
        static_analyzer.subprocess,
        "run",
        fake_run,
    )

    with pytest.raises(RuntimeError, match="analysis failed"):
        static_analyzer.run_analysis_tool(
            ["fake-tool"],
            str(tmp_path),
            "TestTool",
        )


# --------------------------------------------------
# 10. Test actual Ruff and Bandit integration
# --------------------------------------------------

def test_real_static_analysis_tools():

    findings = static_analyzer.analyze_python_code(
        "import os\nprint('hello')\n"
    )

    assert any(
        finding.tool == "Ruff"
        and finding.rule_id == "F401"
        for finding in findings
    )

def test_ruff_unexpected_response_type(monkeypatch):

    def fake_analysis_tool(_command, _working_directory, tool_name):
        if tool_name == "Ruff":
            return {}

        pytest.fail(f"Unexpected tool execution: {tool_name}")

    monkeypatch.setattr(
        static_analyzer,
        "run_analysis_tool",
        fake_analysis_tool,
    )

    with pytest.raises(
        RuntimeError,
        match="Ruff returned an unexpected response",
    ):
        static_analyzer.analyze_python_code("print('Hello')")


def test_bandit_unexpected_response_type(monkeypatch):

    def fake_analysis_tool(_command, _working_directory, tool_name):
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
        RuntimeError,
        match="Bandit returned an unexpected response",
    ):
        static_analyzer.analyze_python_code("print('Hello')")

