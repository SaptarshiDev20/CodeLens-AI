import ast
import json
import subprocess
import sys
import tempfile

from pathlib import Path

from app.schemas.review import AnalysisFinding, Severity


# Project-defined severity policy for selected Ruff rules.

HIGH_RUFF_RULES = {
    "F821",  # Undefined name
    "F822",  # Undefined name in __all__
    "F823",  # Local variable referenced before assignment
}

LOW_RUFF_RULES = {
    "F401",  # Unused import
    "F841",  # Unused local variable
    "I001",  # Unsorted imports
}


def classify_ruff_severity(rule_id: str) -> Severity:
    """
    Assign project-defined severity to Ruff findings.

    These severity levels are CodeLens AI's policy,
    not official severity levels assigned by Ruff.
    """

    if rule_id in HIGH_RUFF_RULES:
        return "HIGH"

    if rule_id in LOW_RUFF_RULES:
        return "LOW"

    return "MEDIUM"


def normalize_bandit_severity(value: str) -> Severity:
    """Normalize Bandit's severity value."""

    severity = value.upper()

    if severity in ("LOW", "MEDIUM", "HIGH"):
        return severity

    return "LOW"


def run_analysis_tool(
    command: list[str],
    working_directory: str,
    tool_name: str
):
    """Execute a static analysis tool and parse its JSON output."""

    try:
        result = subprocess.run(
            command,
            cwd=working_directory,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=10,
            check=False
        )

    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(
            f"{tool_name} analysis timed out."
        ) from exc

    except OSError as exc:
        raise RuntimeError(
            f"{tool_name} could not be started."
        ) from exc

    if result.returncode not in (0, 1):
        raise RuntimeError(
            f"{tool_name} analysis failed: "
            f"{result.stderr.strip() or 'Unknown error'}"
        )

    try:
        return json.loads(result.stdout)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"{tool_name} returned invalid JSON."
        ) from exc


def analyze_python_code(
    code: str
) -> list[AnalysisFinding]:

    findings: list[AnalysisFinding] = []

    # --------------------------------------------------
    # 1. AST: Check Python syntax
    # --------------------------------------------------

    try:
        ast.parse(code)

    except SyntaxError as error:

        findings.append(
            AnalysisFinding(
                tool="AST",
                rule_id="SYNTAX_ERROR",
                severity="HIGH",
                message=error.msg,
                line=error.lineno,
                column=error.offset
            )
        )

        # Do not run Ruff or Bandit on invalid syntax.
        return findings

    # --------------------------------------------------
    # 2. Create temporary source file
    # --------------------------------------------------

    with tempfile.TemporaryDirectory(
        prefix="codelens_"
    ) as temp_directory:

        file_path = Path(temp_directory) / "submitted_code.py"

        file_path.write_text(
            code,
            encoding="utf-8"
        )

        # --------------------------------------------------
        # 3. Ruff: Code quality analysis
        # --------------------------------------------------

        ruff_command = [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--output-format",
            "json",
            "submitted_code.py"
        ]

        ruff_results = run_analysis_tool(
            ruff_command,
            temp_directory,
            "Ruff"
        )

        if not isinstance(ruff_results, list):
            raise RuntimeError(
                "Ruff returned an unexpected response."
            )

        for issue in ruff_results:

            location = issue.get("location") or {}

            rule_id = issue.get("code", "UNKNOWN")

            findings.append(
                AnalysisFinding(
                    tool="Ruff",
                    rule_id=rule_id,
                    severity=classify_ruff_severity(rule_id),
                    message=issue.get(
                        "message",
                        "Code quality issue detected."
                    ),
                    line=location.get("row"),
                    column=location.get("column")
                )
            )

        # --------------------------------------------------
        # 4. Bandit: Security analysis
        # --------------------------------------------------

        bandit_command = [
            sys.executable,
            "-m",
            "bandit",
            "-f",
            "json",
            "submitted_code.py"
        ]

        bandit_results = run_analysis_tool(
            bandit_command,
            temp_directory,
            "Bandit"
        )

        if not isinstance(bandit_results, dict):
            raise RuntimeError(
                "Bandit returned an unexpected response."
            )

        for issue in bandit_results.get("results", []):

            severity = normalize_bandit_severity(
                issue.get("issue_severity", "LOW")
            )

            findings.append(
                AnalysisFinding(
                    tool="Bandit",
                    rule_id=issue.get(
                        "test_id",
                        "UNKNOWN"
                    ),
                    severity=severity,
                    message=issue.get(
                        "issue_text",
                        "Security issue detected."
                    ),
                    line=issue.get("line_number"),
                    column=issue.get("col_offset")
                )
            )

    # --------------------------------------------------
    # 5. Sort findings by severity and source location
    # --------------------------------------------------

    severity_order = {
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 2
    }

    findings.sort(
        key=lambda finding: (
            severity_order[finding.severity],
            finding.line or 0,
            finding.tool
        )
    )

    return findings

