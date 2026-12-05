import ast
import json
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from typing import BinaryIO, TypedDict, cast

from app.schemas.review import AnalysisFinding, Severity

# --------------------------------------------------
# 1. Resource protection configuration
# --------------------------------------------------

# Maximum number of simultaneous static analysis jobs.
MAX_CONCURRENT_ANALYSES = 2

_ANALYSIS_SEMAPHORE = threading.BoundedSemaphore(
    MAX_CONCURRENT_ANALYSES
)

# Maximum combined stdout and stderr per tool execution.
MAX_TOOL_OUTPUT_BYTES = 2 * 1024 * 1024

# Read subprocess output in fixed-size chunks.
OUTPUT_READ_CHUNK_BYTES = 64 * 1024

# Maximum execution time for each analysis tool.
ANALYSIS_TOOL_TIMEOUT_SECONDS = 10


# --------------------------------------------------
# 2. Severity classification configuration
# --------------------------------------------------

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


# --------------------------------------------------
# 3. Approved analysis commands
# --------------------------------------------------

ANALYSIS_COMMANDS: dict[str, tuple[str, ...]] = {
    "Ruff": (
        sys.executable,
        "-m",
        "ruff",
        "check",
        "--output-format",
        "json",
        "submitted_code.py",
    ),
    "Bandit": (
        sys.executable,
        "-m",
        "bandit",
        "-f",
        "json",
        "submitted_code.py",
    ),
}


# --------------------------------------------------
# 4. Subprocess output state
# --------------------------------------------------

class OutputCaptureState(TypedDict):
    total_bytes: int
    output_limit_exceeded: bool
    reader_error: OSError | None


# --------------------------------------------------
# 5. Execute an approved analysis tool
# --------------------------------------------------

def run_analysis_tool(
    tool_name: str,
    working_directory: str,
):
    """
    Run an approved analysis tool with:
    - Command allowlisting
    - Execution timeout
    - Bounded stdout and stderr capture
    - Controlled error handling
    """

    # Reject unsupported analysis tools.
    if tool_name not in ANALYSIS_COMMANDS:
        raise ValueError(
            f"Unsupported analysis tool: {tool_name}"
        )

    command = list(ANALYSIS_COMMANDS[tool_name])

    # --------------------------------------------------
    # Start the subprocess
    # --------------------------------------------------

    try:
        process = subprocess.Popen(
            command,
            cwd=working_directory,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            bufsize=0,
            shell=False,
        )

    except OSError as exc:
        raise RuntimeError(
            f"{tool_name} could not be started."
        ) from exc

    # Popen guarantees these streams exist because PIPE
    # was explicitly supplied for both.
    stdout_stream = cast(BinaryIO, process.stdout)
    stderr_stream = cast(BinaryIO, process.stderr)

    stdout_buffer = bytearray()
    stderr_buffer = bytearray()

    state: OutputCaptureState = {
        "total_bytes": 0,
        "output_limit_exceeded": False,
        "reader_error": None,
    }

    output_lock = threading.Lock()

    # --------------------------------------------------
    # Terminate the subprocess
    # --------------------------------------------------

    def stop_process() -> None:
        try:
            process.kill()
        except OSError:
            # The process may already have exited.
            pass

    # --------------------------------------------------
    # Capture subprocess output safely
    # --------------------------------------------------

    def capture_stream(
        stream: BinaryIO,
        destination: bytearray,
    ) -> None:

        try:
            while True:
                chunk = stream.read(
                    OUTPUT_READ_CHUNK_BYTES
                )

                if not chunk:
                    break

                with output_lock:

                    remaining = max(
                        0,
                        MAX_TOOL_OUTPUT_BYTES
                        - state["total_bytes"],
                    )

                    accepted = chunk[:remaining]

                    destination.extend(accepted)

                    state["total_bytes"] += len(accepted)

                    exceeded = len(accepted) < len(chunk)

                    if exceeded:
                        state["output_limit_exceeded"] = True

                if exceeded:
                    stop_process()

        except OSError as stream_error:

            with output_lock:
                state["reader_error"] = stream_error

            stop_process()

    # --------------------------------------------------
    # Read stdout and stderr simultaneously
    # --------------------------------------------------

    stdout_thread = threading.Thread(
        target=capture_stream,
        args=(stdout_stream, stdout_buffer),
        daemon=True,
    )

    stderr_thread = threading.Thread(
        target=capture_stream,
        args=(stderr_stream, stderr_buffer),
        daemon=True,
    )

    stdout_thread.start()
    stderr_thread.start()

    # --------------------------------------------------
    # Wait for subprocess completion
    # --------------------------------------------------

    timed_out = False

    try:
        process.wait(
            timeout=ANALYSIS_TOOL_TIMEOUT_SECONDS
        )

    except subprocess.TimeoutExpired:
        timed_out = True

        stop_process()

        process.wait()

    finally:
        stdout_thread.join()
        stderr_thread.join()

        stdout_stream.close()
        stderr_stream.close()

    # --------------------------------------------------
    # Handle subprocess errors
    # --------------------------------------------------

    if timed_out:
        raise RuntimeError(
            f"{tool_name} analysis timed out."
        )

    if state["reader_error"] is not None:
        raise RuntimeError(
            f"{tool_name} output could not be read."
        ) from state["reader_error"]

    if state["output_limit_exceeded"]:
        raise RuntimeError(
            f"{tool_name} exceeded the "
            f"{MAX_TOOL_OUTPUT_BYTES}-byte output limit."
        )

    # --------------------------------------------------
    # Decode subprocess output
    # --------------------------------------------------

    stderr_text = stderr_buffer.decode(
        "utf-8",
        errors="replace",
    )

    # Ruff and Bandit may return exit code 1 when findings
    # are detected. This is not necessarily an execution error.
    if process.returncode not in (0, 1):
        raise RuntimeError(
            f"{tool_name} analysis failed: "
            f"{stderr_text.strip() or 'Unknown error'}"
        )

    stdout_text = stdout_buffer.decode(
        "utf-8",
        errors="replace",
    )

    # --------------------------------------------------
    # Parse JSON response
    # --------------------------------------------------

    try:
        return json.loads(stdout_text)

    except json.JSONDecodeError as exc:
        raise RuntimeError(
            f"{tool_name} returned invalid JSON."
        ) from exc


# --------------------------------------------------
# 6. Internal Python code analysis
# --------------------------------------------------

def _analyze_python_code(
    code: str,
) -> list[AnalysisFinding]:

    findings: list[AnalysisFinding] = []

    # --------------------------------------------------
    # AST: Check Python syntax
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
                column=error.offset,
            )
        )

        # Do not run Ruff or Bandit on invalid syntax.
        return findings

    # --------------------------------------------------
    # Create temporary source file
    # --------------------------------------------------

    with tempfile.TemporaryDirectory(
        prefix="codelens_"
    ) as temp_directory:

        file_path = (
            Path(temp_directory) / "submitted_code.py"
        )

        file_path.write_text(
            code,
            encoding="utf-8",
        )

        # --------------------------------------------------
        # Ruff: Code quality analysis
        # --------------------------------------------------

        ruff_results = run_analysis_tool(
            "Ruff",
            temp_directory,
        )

        if not isinstance(ruff_results, list):
            raise TypeError(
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
                        "Code quality issue detected.",
                    ),
                    line=location.get("row"),
                    column=location.get("column"),
                )
            )

        # --------------------------------------------------
        # Bandit: Security analysis
        # --------------------------------------------------

        bandit_results = run_analysis_tool(
            "Bandit",
            temp_directory,
        )

        if not isinstance(bandit_results, dict):
            raise TypeError(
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
                        "UNKNOWN",
                    ),
                    severity=severity,
                    message=issue.get(
                        "issue_text",
                        "Security issue detected.",
                    ),
                    line=issue.get("line_number"),
                    column=issue.get("col_offset"),
                )
            )

    # --------------------------------------------------
    # Sort findings by severity and source location
    # --------------------------------------------------

    severity_order = {
        "HIGH": 0,
        "MEDIUM": 1,
        "LOW": 2,
    }

    findings.sort(
        key=lambda finding: (
            severity_order[finding.severity],
            finding.line or 0,
            finding.tool,
        )
    )

    return findings


# --------------------------------------------------
# 7. Public analysis function with concurrency limit
# --------------------------------------------------

def analyze_python_code(
    code: str,
) -> list[AnalysisFinding]:
    """
    Run static analysis with a concurrency limit.

    Reject additional requests when analysis capacity is full.
    Always release the semaphore after analysis finishes or fails.
    """

    acquired = _ANALYSIS_SEMAPHORE.acquire(
        blocking=False
    )

    if not acquired:
        raise RuntimeError(
            "Static analysis capacity is temporarily exhausted. "
            "Please retry shortly."
        )

    try:
        return _analyze_python_code(code)

    finally:
        _ANALYSIS_SEMAPHORE.release()
