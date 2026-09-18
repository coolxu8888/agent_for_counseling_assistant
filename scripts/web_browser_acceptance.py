"""Portable browser acceptance runner for the local web workbench.

The runner owns an isolated service fixture and delegates only browser actions to
the companion Playwright script.  It is intentionally independent from the
release gate: this module does not change product code or alter the existing
static acceptance checks.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import types
from pathlib import Path
from typing import Any, Dict, Iterator, Mapping, Optional, Sequence, Tuple


ROOT = Path(__file__).resolve().parents[1]
SCRIPT_DIR = Path(__file__).resolve().parent
JS_RUNNER = SCRIPT_DIR / "web_browser_acceptance.cjs"

SYNTHETIC_ENV = {
    "DEEPSEEK_API_KEY": "",
    "WORKBENCH_ALLOW_SIGNUP": "false",
    "WORKBENCH_SIGNUP_INVITE_CODE": "",
    "WORKBENCH_CONTINUATION_MIN_INTERVAL_MS": "0",
    "WORKBENCH_USER": "syntheticqa",
    "WORKBENCH_PASSWORD": "SyntheticQa123!",
    "WORKBENCH_ADMIN_USER": "syntheticqa",
}

VIEWPORTS = [
    {"width": 1440, "height": 1000},
    {"width": 390, "height": 844},
]

LIMITATIONS = [
    "Model execution and continuation transport use deterministic synthetic providers.",
    "Physical operating-system IME composition is not exercised; browser composition events are.",
    "Real-model, Word desktop-visual, and target-host/deployment behavior remain unverified.",
]

_ABSOLUTE_PATH_RE = re.compile(r"(?:[A-Za-z]:[\\/]|\\\\|/(?:Users|private|tmp|var|home|mnt)/)[^\s\"']+")
_SENSITIVE_KEY_RE = re.compile(
    r"(?:password|passwd|token|authorization|cookie|request[_-]?body|raw[_-]?body|secret|api[_-]?key)",
    re.IGNORECASE,
)


class AcceptanceRunnerError(RuntimeError):
    """An infrastructure or report-contract error in the acceptance runner."""


def parse_args(argv: Optional[Sequence[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run reproducible synthetic-model browser acceptance against a loopback fixture."
    )
    parser.add_argument("--node", required=True, type=Path, help="Node executable used to run Playwright.")
    parser.add_argument(
        "--playwright-module",
        required=True,
        type=Path,
        help="Playwright package directory or entry module; no package installation is attempted.",
    )
    parser.add_argument(
        "--browser-executable",
        required=True,
        type=Path,
        help="Browser executable passed to Playwright.",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=None,
        help="Parent directory for a new evidence directory (defaults to the system temp directory).",
    )
    return parser.parse_args(argv)


def create_run_directory(output_dir: Optional[Path]) -> Path:
    """Create a new evidence directory without reusing or overwriting prior evidence."""

    parent = Path(output_dir) if output_dir is not None else Path(tempfile.gettempdir())
    parent.mkdir(parents=True, exist_ok=True)
    if not parent.is_dir():
        raise AcceptanceRunnerError(f"Output parent is not a directory: {parent}")
    return Path(tempfile.mkdtemp(prefix="web-browser-acceptance-", dir=str(parent)))


def source_commit() -> str:
    """Return the exact source commit for the checkout containing this runner."""

    try:
        completed = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(ROOT),
            check=True,
            capture_output=True,
            text=True,
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise AcceptanceRunnerError("Unable to determine the source commit.") from exc
    commit = completed.stdout.strip()
    if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
        raise AcceptanceRunnerError("Git did not return an exact source commit.")
    return commit


def _safe_text(value: Any, *, fixture_root: Optional[Path] = None) -> str:
    """Render diagnostics without paths, credentials, request bodies, or tokens."""

    text = str(value or "")
    if fixture_root:
        candidates = {str(fixture_root), str(fixture_root.resolve())}
        for candidate in candidates:
            text = text.replace(candidate, "<fixture>")
    text = _ABSOLUTE_PATH_RE.sub("<path>", text)
    text = re.sub(
        r"(?i)(?:password|passwd|token|authorization|cookie|secret|api[_-]?key)\s*[=:]\s*[^\s,;]+",
        "<redacted>",
        text,
    )
    return text[:1000]


def _safe_value(value: Any, *, fixture_root: Optional[Path] = None, key: str = "") -> Any:
    """Allowlist report-shaped values and remove unsafe fields from nested input."""

    if _SENSITIVE_KEY_RE.search(key):
        return None
    if isinstance(value, Mapping):
        rendered: Dict[str, Any] = {}
        for raw_key, raw_value in value.items():
            name = str(raw_key)
            if _SENSITIVE_KEY_RE.search(name):
                continue
            rendered[name] = _safe_value(raw_value, fixture_root=fixture_root, key=name)
        return rendered
    if isinstance(value, list):
        return [_safe_value(item, fixture_root=fixture_root, key=key) for item in value]
    if isinstance(value, tuple):
        return [_safe_value(item, fixture_root=fixture_root, key=key) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return _safe_text(value, fixture_root=fixture_root) if isinstance(value, str) else value
    return _safe_text(value, fixture_root=fixture_root)


def _normalise_screenshots(value: Any) -> list[str]:
    names: list[str] = []
    if not isinstance(value, list):
        return names
    for item in value:
        candidate = Path(str(item or ""))
        if candidate.name == str(item) and candidate.name and candidate.name not in names:
            names.append(candidate.name)
    return names


def _normalise_browser_result(value: Mapping[str, Any], fixture_root: Optional[Path]) -> Dict[str, Any]:
    status = str(value.get("status") or "").upper()
    if status not in {"PASS", "FAIL", "ERROR"}:
        raise AcceptanceRunnerError("Browser report has no valid status.")

    scenarios = value.get("scenarios")
    if not isinstance(scenarios, list) or not scenarios:
        raise AcceptanceRunnerError("Browser report is missing scenarios.")
    normalised_scenarios = []
    for item in scenarios:
        if not isinstance(item, Mapping):
            raise AcceptanceRunnerError("Browser report contains a malformed scenario.")
        scenario_status = str(item.get("status") or "").upper()
        if scenario_status not in {"PASS", "FAIL", "ERROR"}:
            raise AcceptanceRunnerError("Browser report contains a scenario without PASS/FAIL/ERROR status.")
        normalised_scenarios.append(
            {
                "name": _safe_text(item.get("name") or "unnamed", fixture_root=fixture_root),
                "status": scenario_status,
                **(
                    {"detail": _safe_text(item.get("detail"), fixture_root=fixture_root)}
                    if item.get("detail") is not None
                    else {}
                ),
                **(
                    {"screenshots": _normalise_screenshots(item.get("screenshots"))}
                    if item.get("screenshots") is not None
                    else {}
                ),
            }
        )

    browser = value.get("browser") if isinstance(value.get("browser"), Mapping) else {}
    version = _safe_text(browser.get("version") or "unknown", fixture_root=fixture_root)
    name = _safe_text(browser.get("name") or "unknown", fixture_root=fixture_root)
    viewports = value.get("viewports") if isinstance(value.get("viewports"), list) else []
    clean_viewports = []
    for item in viewports:
        if isinstance(item, Mapping) and isinstance(item.get("width"), int) and isinstance(item.get("height"), int):
            clean_viewports.append({"width": item["width"], "height": item["height"]})

    api_status_summary = []
    raw_api = value.get("api_status_summary")
    if isinstance(raw_api, list):
        for item in raw_api:
            if not isinstance(item, Mapping):
                continue
            endpoint = str(item.get("endpoint") or "")
            if not endpoint.startswith("/api/") or "?" in endpoint or "#" in endpoint:
                continue
            status_code = item.get("status")
            if not isinstance(status_code, int):
                continue
            row = {"endpoint": endpoint, "status": status_code}
            if isinstance(item.get("count"), int):
                row["count"] = item["count"]
            if isinstance(item.get("method"), str):
                row["method"] = item["method"]
            api_status_summary.append(row)

    console_errors = []
    if isinstance(value.get("console_errors"), list):
        console_errors = [_safe_text(item, fixture_root=fixture_root) for item in value["console_errors"] if item]

    return {
        "status": status,
        "browser": {"name": name, "version": version},
        "viewports": clean_viewports,
        "scenarios": normalised_scenarios,
        "console_errors": console_errors,
        "api_status_summary": api_status_summary,
        "screenshots": _normalise_screenshots(value.get("screenshots")),
        "edited_docx": (
            Path(str(value["edited_docx"])).name
            if value.get("edited_docx") and Path(str(value["edited_docx"])).name == str(value["edited_docx"])
            else None
        ),
        "provider_error_events": [
            _safe_text(item, fixture_root=fixture_root)
            for item in value.get("provider_error_events", [])
            if item
        ]
        if isinstance(value.get("provider_error_events"), list)
        else [],
    }


def build_report(
    *,
    source_commit: str,
    browser_result: Optional[Mapping[str, Any]],
    process_returncode: Optional[int],
    launch_error: Optional[str],
    report_path: Path,
    fixture_root: Optional[Path] = None,
) -> Dict[str, Any]:
    """Build the stable, sanitized JSON report and never promote a false PASS."""

    normalised: Optional[Dict[str, Any]] = None
    report_error = launch_error
    if browser_result is not None:
        try:
            normalised = _normalise_browser_result(browser_result, fixture_root)
        except AcceptanceRunnerError as exc:
            report_error = report_error or str(exc)

    if report_error or normalised is None:
        status = "ERROR"
        scenarios = [
            {
                "name": "browser-launch-and-report",
                "status": "ERROR",
                "detail": _safe_text(report_error or "Browser report was missing.", fixture_root=fixture_root),
            }
        ]
        browser = {"name": "unknown", "version": "unknown"}
        viewports = list(VIEWPORTS)
        console_errors: list[str] = []
        api_status_summary: list[dict[str, Any]] = []
        screenshots: list[str] = []
        edited_docx = None
        provider_error_events: list[str] = []
    else:
        status = normalised["status"]
        scenarios = normalised["scenarios"]
        browser = normalised["browser"]
        viewports = normalised["viewports"] or list(VIEWPORTS)
        console_errors = normalised["console_errors"]
        api_status_summary = normalised["api_status_summary"]
        screenshots = normalised["screenshots"]
        edited_docx = normalised["edited_docx"]
        provider_error_events = normalised["provider_error_events"]

        if process_returncode != 0:
            status = "ERROR" if status == "PASS" else status
        if status == "PASS" and any(item["status"] != "PASS" for item in scenarios):
            status = "FAIL"
        if status == "PASS" and console_errors:
            status = "FAIL"
        if status == "PASS" and process_returncode not in (0, None):
            status = "ERROR"
        if status == "PASS" and process_returncode is None:
            status = "ERROR"

    report: Dict[str, Any] = {
        "status": status,
        "verdict": status,
        "process_exit_code": process_returncode,
        "source_commit": source_commit,
        "browser": browser,
        "viewports": viewports,
        "scenarios": scenarios,
        "console_errors": console_errors,
        "api_status_summary": api_status_summary,
        "screenshots": screenshots,
        "edited_docx": edited_docx,
        "synthetic_model_only": True,
        "synthetic_components": ["run_agent_once", "run_continuation"],
        "provider_error_events": provider_error_events,
        "remaining_limitations": LIMITATIONS,
        "report_file": report_path.name,
    }
    # Re-run a final key/value scrub so report extensions cannot accidentally
    # reintroduce request bodies or fixture paths.
    return _safe_value(report, fixture_root=fixture_root)


@contextlib.contextmanager
def synthetic_fixture() -> Iterator[Tuple[types.ModuleType, Path]]:
    """Load the service with every mutable root redirected into a fresh temp tree."""

    source_path = (ROOT / "scripts" / "web_workbench.py").resolve()
    if not source_path.is_file():
        raise AcceptanceRunnerError(f"Service source is missing: {source_path}")
    source_scripts = str(source_path.parent)
    if source_scripts not in sys.path:
        sys.path.insert(0, source_scripts)

    previous_env = {key: os.environ.get(key) for key in SYNTHETIC_ENV}
    os.environ.update(SYNTHETIC_ENV)
    module: Optional[types.ModuleType] = None
    with tempfile.TemporaryDirectory(prefix="web-browser-acceptance-fixture-") as raw_root:
        temp_root = Path(raw_root)
        module_name = f"_web_browser_acceptance_{id(temp_root)}"
        module = types.ModuleType(module_name)
        # Set this before exec: web_workbench derives SCRIPT_DIR/ROOT from
        # __file__, and the initial STORE must therefore already be temporary.
        module.__file__ = str(temp_root / "scripts" / "web_workbench.py")
        module.__package__ = ""
        module.__name__ = module_name
        source = source_path.read_text(encoding="utf-8")
        try:
            exec(compile(source, str(source_path), "exec"), module.__dict__)

            data_root = temp_root / "workbench-data"
            module.DATA_ROOT = data_root
            module.DB_PATH = data_root / "workbench.sqlite3"
            module.UPLOAD_ROOT = data_root / "uploads"
            module.RUN_ROOT = temp_root / "agent-runs"
            module.RUN_LOG_PATH = temp_root / "workbench-run-log.jsonl"
            module.WEB_ROOT = ROOT / "web-workbench"
            module.DOCS_ROOT = ROOT / "docs"
            module.ICON_PATH = ROOT / "Gemini_Generated_Image_agent图标.png"
            module.STORE = module.WorkbenchStore(module.DB_PATH, module.UPLOAD_ROOT)
            module.RUN_ROOT.mkdir(parents=True, exist_ok=True)
            module._DOCUMENT_MODULE = None

            # resolve_static_path's default argument was bound during exec,
            # before WEB_ROOT was patched to the current checkout.
            original_static_resolver = module.resolve_static_path
            module.resolve_static_path = lambda request_path: original_static_resolver(
                request_path, module.WEB_ROOT
            )

            counter = {"value": 0}

            def fake_run(workflow, inline_input, dry_run=False, structured=True, docx=False):
                if "[QA_FAIL]" in inline_input:
                    raise RuntimeError("synthetic provider timeout")
                time.sleep(0.12)
                counter["value"] += 1
                run_dir = module.RUN_ROOT / f"qa-run-{counter['value']}"
                run_dir.mkdir(parents=True, exist_ok=False)
                text = (
                    "# 会谈记录\n\n合成测试：本次记录了日常睡眠与工作压力。\n\n"
                    "## 下次关注\n\n继续核实睡眠变化与练习反馈。"
                )
                metadata = {
                    "status": "success",
                    "workflow": workflow,
                    "provider": "deepseek",
                    "model": "synthetic-model",
                    "usage": {"prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160},
                    "latency_seconds": 0.12,
                }
                (run_dir / "input.json").write_text(
                    json.dumps({"input": inline_input}, ensure_ascii=False), encoding="utf-8"
                )
                (run_dir / "clean_output.md").write_text(text, encoding="utf-8")
                (run_dir / "structured_output.json").write_text(
                    json.dumps({"workflow": workflow, "content": text}, ensure_ascii=False), encoding="utf-8"
                )
                (run_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
                for name in ("structured_check.json", "safety_check.json"):
                    (run_dir / name).write_text('{"status":"PASS"}', encoding="utf-8")
                if docx:
                    from docx import Document

                    document = Document()
                    document.add_heading("合成会谈记录", 0)
                    document.add_paragraph("合成测试：本次记录了日常睡眠与工作压力。")
                    document.save(str(run_dir / "output.docx"))
                    (run_dir / "docx_check.json").write_text('{"status":"PASS"}', encoding="utf-8")
                return module.AgentRunResult(workflow, "success", run_dir)

            def fake_continuation(prefix, context=""):
                time.sleep(0.08)
                return {"completion": "，并进一步核实本次记录中的变化。"}

            module.run_agent_once = fake_run
            module.run_continuation = fake_continuation
            module.WorkbenchHandler.log_message = lambda self, *args: None
            yield module, temp_root
        finally:
            if module is not None:
                module.STORE = None
            for key, value in previous_env.items():
                if value is None:
                    os.environ.pop(key, None)
                else:
                    os.environ[key] = value


@contextlib.contextmanager
def running_server(module: types.ModuleType) -> Iterator[str]:
    """Run the fixture on an ephemeral loopback port and always shut it down."""

    server = module.create_server("127.0.0.1", 0)
    old_log_message = module.WorkbenchHandler.log_message
    module.WorkbenchHandler.log_message = lambda self, *args: None
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://{server.server_address[0]}:{server.server_address[1]}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        module.WorkbenchHandler.log_message = old_log_message


def _validate_tool_paths(args: argparse.Namespace) -> None:
    for label, path in (
        ("node", args.node),
        ("playwright module", args.playwright_module),
        ("browser executable", args.browser_executable),
    ):
        resolved = Path(path).expanduser().resolve()
        if not resolved.exists():
            raise AcceptanceRunnerError(f"{label} does not exist: {path}")
        if label != "playwright module" and not resolved.is_file():
            raise AcceptanceRunnerError(f"{label} is not a file: {path}")


def _load_browser_result(path: Path) -> Mapping[str, Any]:
    if not path.is_file():
        raise AcceptanceRunnerError("Browser report was not produced.")
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AcceptanceRunnerError("Browser report was malformed.") from exc
    if not isinstance(value, Mapping):
        raise AcceptanceRunnerError("Browser report root must be an object.")
    return value


def _write_report(path: Path, report: Mapping[str, Any]) -> None:
    # The run directory is unique, but exclusive creation preserves the
    # never-overwrite contract if a caller races or reuses a directory.
    with path.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write("\n")


def run_acceptance(args: argparse.Namespace) -> Tuple[int, Path, Dict[str, Any]]:
    """Run the fixture and browser, returning process code, report path, report."""

    run_dir = create_run_directory(args.output_dir)
    report_path = run_dir / "report.json"
    commit = "unknown"
    browser_result: Optional[Mapping[str, Any]] = None
    process_returncode: Optional[int] = None
    launch_error: Optional[str] = None
    fixture_root: Optional[Path] = None
    result_path: Optional[Path] = None

    try:
        commit = source_commit()
    except AcceptanceRunnerError as exc:
        launch_error = str(exc)

    try:
        _validate_tool_paths(args)
    except AcceptanceRunnerError as exc:
        launch_error = launch_error or str(exc)

    if launch_error is None:
        try:
            with synthetic_fixture() as (module, fixture):
                fixture_root = fixture
                with running_server(module) as base_url:
                    result_path = run_dir / "browser_result.json"
                    node_env = os.environ.copy()
                    node_env.update(
                        {
                            "WEB_BROWSER_ACCEPTANCE_PLAYWRIGHT_MODULE": str(
                                Path(args.playwright_module).expanduser().resolve()
                            ),
                            "WEB_BROWSER_ACCEPTANCE_BROWSER_EXECUTABLE": str(
                                Path(args.browser_executable).expanduser().resolve()
                            ),
                            "WEB_BROWSER_ACCEPTANCE_RESULT_PATH": str(result_path),
                            "WEB_BROWSER_ACCEPTANCE_OUTPUT_DIR": str(run_dir),
                        }
                    )
                    completed = subprocess.run(
                        [
                            str(Path(args.node).expanduser().resolve()),
                            str(JS_RUNNER),
                            base_url,
                            str(run_dir),
                        ],
                        cwd=str(ROOT),
                        env=node_env,
                        capture_output=True,
                        text=True,
                        timeout=300,
                    )
                    process_returncode = completed.returncode
                    try:
                        browser_result = _load_browser_result(result_path)
                    except AcceptanceRunnerError as exc:
                        launch_error = str(exc)
                    if process_returncode != 0 and browser_result is None:
                        launch_error = launch_error or "Browser process failed without a valid report."
        except subprocess.TimeoutExpired:
            process_returncode = 124
            launch_error = "Browser process timed out."
        except (OSError, AcceptanceRunnerError) as exc:
            launch_error = _safe_text(exc, fixture_root=fixture_root)
        except Exception as exc:  # fixture/server failure must become explicit ERROR
            launch_error = _safe_text(exc, fixture_root=fixture_root)

    if result_path is not None:
        with contextlib.suppress(OSError):
            result_path.unlink()

    report = build_report(
        source_commit=commit,
        browser_result=browser_result,
        process_returncode=process_returncode,
        launch_error=launch_error,
        report_path=report_path,
        fixture_root=fixture_root,
    )
    _write_report(report_path, report)
    exit_code = 0 if report["status"] == "PASS" else 1
    print(f"REPORT {report_path}")
    print(f"VERDICT {report['status']}")
    return exit_code, report_path, report


def main(argv: Optional[Sequence[str]] = None) -> int:
    try:
        args = parse_args(argv)
        exit_code, _report_path, _report = run_acceptance(args)
        return exit_code
    except Exception as exc:
        # Argument errors are handled by argparse.  Runtime setup errors still
        # get a concise non-zero result, but cannot create a report if no run
        # directory was available yet.
        print(f"ERROR {_safe_text(exc)}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
