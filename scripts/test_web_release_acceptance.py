"""Local release-acceptance gate for the Web workbench.

The executable gate is intentionally separate from the existing unit-test
suite: ``--mode baseline`` proves the currently available local slice,
``--mode integration`` covers local A/B/C integration without target-host
requirements, and the default ``--mode release`` also includes target evidence.
Every unintegrated or unverified gate remains explicit and exits non-zero until
it is exercised by a behavioral probe.
"""

import argparse
import base64
import json
import os
import re
import sys
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = ROOT / "web-workbench"
CONTRACT_ROOT = ROOT / "docs" / "contracts"

PASS = "PASS"
FAIL = "FAIL"
ERROR = "ERROR"
MISSING = "MISSING"
UNVERIFIED = "UNVERIFIED"
BLOCKING_STATUSES = {FAIL, ERROR, MISSING, UNVERIFIED}
SCOPES_BY_MODE = {
    "baseline": ("baseline",),
    "integration": ("baseline", "new"),
    "release": ("baseline", "new", "target"),
}


@dataclass(frozen=True)
class AcceptanceResult:
    id: str
    title: str
    status: str
    evidence: str
    scope: str = "local"
    required: bool = True
    evidence_type: str = "behavior"

    def __post_init__(self):
        if self.status == PASS and self.evidence_type == "static-readiness":
            raise ValueError("static readiness evidence cannot produce PASS")

    def as_dict(self):
        return asdict(self)


@dataclass
class AcceptanceReport:
    results: list[AcceptanceResult]

    def exit_code(self, mode="release"):
        if mode == "baseline":
            return 1 if any(item.status in {FAIL, ERROR} for item in self.results if item.required) else 0
        return 2 if any(item.status in BLOCKING_STATUSES for item in self.results if item.required) else 0

    def summary(self):
        return {
            status: sum(1 for item in self.results if item.status == status)
            for status in (PASS, FAIL, ERROR, MISSING, UNVERIFIED)
        }

    def render_text(self):
        lines = ["Web release acceptance", "======================="]
        for item in self.results:
            lines.append(
                f"[{item.status:<10}] ({item.evidence_type}) {item.id}: {item.title} — {item.evidence}"
            )
        counts = self.summary()
        lines.append("")
        lines.append("Summary: " + ", ".join(f"{key}={value}" for key, value in counts.items()))
        return "\n".join(lines)

    def render_json(self):
        return json.dumps(
            {"results": [item.as_dict() for item in self.results], "summary": self.summary()},
            ensure_ascii=False,
            indent=2,
        )


class HttpClient:
    """Small cookie-preserving client used only against the local test server."""

    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        cookie_jar = urllib.request.HTTPCookieProcessor()
        # Loopback acceptance traffic must not inherit a workstation proxy.
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), cookie_jar)

    def request(self, method, path, payload=None):
        parsed = urllib.parse.urlsplit(path)
        url = path if parsed.scheme else f"{self.base_url}{path}"
        encoded = None
        headers = {"Accept": "application/json"}
        if payload is not None:
            encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=encoded, method=method.upper(), headers=headers)
        try:
            with self.opener.open(request, timeout=8) as response:
                body = response.read()
                return response.status, _decode_json(body), dict(response.headers.items()), body
        except urllib.error.HTTPError as exc:
            body = exc.read()
            return exc.code, _decode_json(body), dict(exc.headers.items()), body


def _decode_json(body):
    if not body:
        return {}
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {}


def _response_body(response):
    return json.loads(response[2].decode("utf-8"))


def _safe_error(exc, root=None):
    detail = str(exc).splitlines()[0][:180] or type(exc).__name__
    if root:
        detail = detail.replace(str(root), "<temp>")
    return f"{type(exc).__name__}: {detail}"


@contextmanager
def temp_workbench():
    """Load the existing service with all mutable roots redirected to a temp tree."""

    source_path = (Path(__file__).resolve().parent / "web_workbench.py").resolve()
    source_scripts = str(source_path.parent)
    if source_scripts not in sys.path:
        sys.path.insert(0, source_scripts)

    with tempfile.TemporaryDirectory(prefix="web-release-acceptance-") as raw_root:
        temp_root = Path(raw_root)
        module_name = f"_web_release_acceptance_{id(temp_root)}"
        module = types.ModuleType(module_name)
        module.__file__ = str(temp_root / "scripts" / "web_workbench.py")
        module.__package__ = ""
        module.__name__ = module_name
        source = source_path.read_text(encoding="utf-8")
        exec(compile(source, str(source_path), "exec"), module.__dict__)

        data_root = temp_root / "workbench-data"
        module.DATA_ROOT = data_root
        module.DB_PATH = data_root / "workbench.sqlite3"
        module.UPLOAD_ROOT = data_root / "uploads"
        module.RUN_ROOT = temp_root / "agent-runs"
        module.RUN_LOG_PATH = temp_root / "workbench-run-log.jsonl"
        module.WEB_ROOT = WEB_ROOT
        module.DOCS_ROOT = ROOT / "docs"
        module.STORE = module.WorkbenchStore(module.DB_PATH, module.UPLOAD_ROOT)
        try:
            yield module, temp_root
        finally:
            module.STORE = None


@contextmanager
def running_server(module):
    """Serve the patched module on an ephemeral loopback port."""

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
        thread.join(timeout=3)
        module.WorkbenchHandler.log_message = old_log_message


def _fake_agent_factory(module, include_docx=True, metadata=None):
    counter = {"value": 0}

    def fake_run(workflow, inline_input, dry_run=False, structured=True, docx=False):
        counter["value"] += 1
        run_dir = module.RUN_ROOT / f"synthetic-run-{counter['value']}"
        run_dir.mkdir(parents=True, exist_ok=False)
        (run_dir / "clean_output.md").write_text(
            f"Synthetic output {counter['value']} for {workflow}", encoding="utf-8"
        )
        if structured:
            (run_dir / "structured_output.json").write_text(
                json.dumps({"workflow": workflow, "content": "synthetic"}), encoding="utf-8"
            )
            (run_dir / "structured_check.json").write_text(
                json.dumps({"status": "PASS"}), encoding="utf-8"
            )
            (run_dir / "safety_check.json").write_text(
                json.dumps({"status": "PASS"}), encoding="utf-8"
            )
        (run_dir / "metadata.json").write_text(
            json.dumps(metadata or {"status": "success"}), encoding="utf-8"
        )
        if include_docx and docx:
            (run_dir / "output.docx").write_bytes(b"synthetic-docx")
            (run_dir / "docx_check.json").write_text(
                json.dumps({"status": "PASS"}), encoding="utf-8"
            )
        return module.AgentRunResult(workflow, "success", run_dir)

    return fake_run


def _new_user(module, username, password):
    return module.STORE.create_user(username, password)


def scopes_for_mode(mode):
    try:
        return SCOPES_BY_MODE[mode]
    except KeyError as exc:
        raise ValueError(f"Unknown acceptance mode: {mode}") from exc


def check_local_main_flow():
    """Exercise login -> case -> AUTO -> Word download -> history reopen."""

    try:
        with temp_workbench() as (module, temp_root):
            owner = _new_user(module, "release.e", "release-pass-123")
            fake_run = _fake_agent_factory(module, include_docx=True)
            with patch.object(module, "run_agent_once", side_effect=fake_run):
                with running_server(module) as base_url:
                    anonymous = HttpClient(base_url)
                    status, session, _headers, _body = anonymous.request("GET", "/api/session")
                    if status != 200 or session.get("authenticated") is not False:
                        raise AssertionError("anonymous session did not remain unauthenticated")
                    with patch.dict(
                        os.environ,
                        {"WORKBENCH_ALLOW_SIGNUP": "false", "WORKBENCH_SIGNUP_INVITE_CODE": ""},
                        clear=False,
                    ):
                        status, signup, _headers, _body = anonymous.request(
                            "POST",
                            "/api/signup",
                            {
                                "username": "release.signup",
                                "password": "signup-pass-123",
                                "password_confirm": "signup-pass-123",
                            },
                        )
                    if status != 403 or signup.get("status") != "error":
                        raise AssertionError("default public signup was not disabled")

                    client = HttpClient(base_url)
                    status, login, _headers, _body = client.request(
                        "POST", "/api/login", {"username": owner["username"], "password": "release-pass-123"}
                    )
                    if status != 200 or login.get("status") != "success":
                        raise AssertionError("synthetic account login failed")

                    status, case_payload, _headers, _body = client.request(
                        "POST",
                        "/api/cases",
                        {"action": "create", "title": "Synthetic case E-001", "client_code": "E001", "notes": "synthetic"},
                    )
                    if status != 200 or case_payload.get("status") != "success":
                        raise AssertionError("case creation failed")
                    case_id = case_payload["case"]["id"]

                    status, detail, _headers, _body = client.request(
                        "POST", "/api/cases", {"action": "detail", "case_id": case_id}
                    )
                    if status != 200 or detail.get("case", {}).get("id") != case_id:
                        raise AssertionError("case selection/detail failed")

                    status, run_payload, _headers, _body = client.request(
                        "POST",
                        "/api/run",
                        {
                            "workflow": "AUTO",
                            "input": "请根据去标识化会谈材料整理记录并生成 Word。",
                            "case_id": case_id,
                            "structured": True,
                            "render_docx": True,
                        },
                    )
                    if status != 200 or run_payload.get("status") != "success":
                        raise AssertionError("AUTO run failed")
                    if not run_payload.get("docx", {}).get("download_url"):
                        raise AssertionError("Word artifact was not exposed")

                    status, _download_payload, _headers, body = client.request(
                        "GET", run_payload["docx"]["download_url"]
                    )
                    if status != 200 or body != b"synthetic-docx":
                        raise AssertionError("Word download failed")

                    status, history, _headers, _body = client.request(
                        "POST", "/api/runs", {"action": "detail", "run_dir": run_payload["run_dir"]}
                    )
                    if status != 200 or history.get("clean_output") != run_payload.get("clean_output"):
                        raise AssertionError("history reopen did not restore output")

            return AcceptanceResult(
                "local-main-flow",
                "登录→选案→AUTO→Word 下载→历史重开",
                PASS,
                "Synthetic HTTP flow passed: /api/session, /api/login, /api/cases, /api/run, /files, and /api/runs detail.",
                scope="baseline",
            )
    except Exception as exc:
        return AcceptanceResult(
            "local-main-flow",
            "登录→选案→AUTO→Word 下载→历史重开",
            ERROR,
            _safe_error(exc),
            scope="baseline",
        )


def check_local_isolation():
    """Probe anonymous and cross-account resource access, including desktop /api/run."""

    try:
        with temp_workbench() as (module, temp_root):
            owner = _new_user(module, "release.owner", "owner-pass-123")
            other = _new_user(module, "release.other", "other-pass-123")
            fake_run = _fake_agent_factory(module, include_docx=True)
            violations = []
            with patch.object(module, "run_agent_once", side_effect=fake_run):
                with running_server(module) as base_url:
                    owner_client = HttpClient(base_url)
                    other_client = HttpClient(base_url)
                    status, _payload, _headers, _body = owner_client.request(
                        "POST", "/api/login", {"username": owner["username"], "password": "owner-pass-123"}
                    )
                    if status != 200:
                        raise AssertionError("owner login failed")
                    status, _payload, _headers, _body = other_client.request(
                        "POST", "/api/login", {"username": other["username"], "password": "other-pass-123"}
                    )
                    if status != 200:
                        raise AssertionError("second account login failed")

                    status, created, _headers, _body = owner_client.request(
                        "POST", "/api/cases", {"action": "create", "title": "Owner case", "client_code": "OWN"}
                    )
                    if status != 200:
                        raise AssertionError("owner case creation failed")
                    case_id = created["case"]["id"]
                    status, run_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/run",
                        {"workflow": "W3", "input": "Synthetic session note.", "case_id": case_id, "render_docx": True},
                    )
                    if status != 200:
                        raise AssertionError("owner run setup failed")

                    status, _payload, _headers, _body = other_client.request(
                        "POST", "/api/cases", {"action": "detail", "case_id": case_id}
                    )
                    if status not in {403, 404}:
                        violations.append(f"foreign case detail status={status}")

                    status, _payload, _headers, _body = other_client.request(
                        "POST", "/api/runs", {"action": "detail", "run_dir": run_payload["run_dir"]}
                    )
                    if status not in {403, 404}:
                        violations.append(f"foreign run detail status={status}")

                    status, _payload, _headers, _body = other_client.request(
                        "GET", run_payload["docx"]["download_url"]
                    )
                    if status not in {403, 404}:
                        violations.append(f"foreign artifact download status={status}")

                    status, _payload, _headers, _body = other_client.request(
                        "POST",
                        "/api/run",
                        {"workflow": "W3", "input": "Synthetic foreign-case run.", "case_id": case_id},
                    )
                    if status not in {400, 403, 404}:
                        violations.append(f"desktop /api/run accepted foreign case status={status}")

                    status, _payload, _headers, _body = other_client.request(
                        "POST",
                        "/api/upload",
                        {
                            "filename": "synthetic.docx",
                            "content_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                            "content_base64": base64.b64encode(b"synthetic").decode("ascii"),
                            "case_id": case_id,
                        },
                    )
                    if status not in {400, 403, 404}:
                        violations.append(f"upload accepted foreign case status={status}")

            if violations:
                return AcceptanceResult(
                    "local-resource-isolation",
                    "匿名与跨账号个案/运行/上传/下载拒绝",
                    FAIL,
                    "; ".join(violations),
                    scope="baseline",
                )
            return AcceptanceResult(
                "local-resource-isolation",
                "匿名与跨账号个案/运行/上传/下载拒绝",
                PASS,
                "Synthetic second-account probes returned only ownership errors for case, run, upload, and artifact paths.",
                scope="baseline",
            )
    except Exception as exc:
        return AcceptanceResult(
            "local-resource-isolation",
            "匿名与跨账号个案/运行/上传/下载拒绝",
            ERROR,
            _safe_error(exc),
            scope="baseline",
        )


def check_local_failure_modes():
    """Check timeout sanitization and render failure retention without model calls."""

    try:
        with temp_workbench() as (module, temp_root):
            with patch.object(module, "run_agent_once", side_effect=TimeoutError("synthetic provider timeout")):
                status, _headers, body = module.handle_api_run({"workflow": "AUTO", "input": "synthetic timeout"})
            if status != 500 or b"synthetic provider" in body:
                raise AssertionError("timeout response leaked details or wrong status")

            user = _new_user(module, "release.render", "render-pass-123")
            case = module.STORE.create_case(user["id"], "Render failure case", client_code="RF")
            run_dir = module.RUN_ROOT / "synthetic-render-failure"
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("text must survive render failure", encoding="utf-8")
            (run_dir / "structured_output.json").write_text('{"workflow":"W3"}', encoding="utf-8")
            metadata = {"status": "success", "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7}}
            (run_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            module.STORE.register_run_artifact(user["id"], str(run_dir), workflow="W3", case_id=case["id"])
            with patch.object(module, "render_docx", return_value={"status": "FAIL", "message": "synthetic render failure"}):
                status, _headers, _body = module.handle_render_docx(
                    {"run_dir": str(run_dir), "user_id": user["id"]}
                )
            if status != 500:
                raise AssertionError("render failure did not return an error")
            if (run_dir / "clean_output.md").read_text(encoding="utf-8") != "text must survive render failure":
                raise AssertionError("render failure discarded generated text")
            if json.loads((run_dir / "metadata.json").read_text(encoding="utf-8"))["usage"]["total_tokens"] != 7:
                raise AssertionError("render failure discarded recorded usage")

        return AcceptanceResult(
            "local-failure-modes",
            "超时与 Word 渲染失败保留结果并脱敏",
            PASS,
            "Synthetic timeout was sanitized; render failure retained clean text and recorded usage.",
            scope="baseline",
        )
    except Exception as exc:
        return AcceptanceResult(
            "local-failure-modes",
            "超时与 Word 渲染失败保留结果并脱敏",
            ERROR,
            _safe_error(exc),
            scope="baseline",
        )


def check_local_backup_restore():
    """Exercise the existing logical workspace backup and restore in a fresh temp root."""

    try:
        with temp_workbench() as (source, source_root):
            source_user = _new_user(source, "release.backup", "backup-pass-123")
            case = source.STORE.create_case(source_user["id"], "Backup synthetic case", client_code="BK")
            upload = source.STORE.store_upload(
                source_user["id"],
                "synthetic.txt",
                base64.b64encode(b"synthetic upload").decode("ascii"),
                content_type="text/plain",
                case_id=case["id"],
            )
            run_dir = source.RUN_ROOT / "synthetic-backup-run"
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("synthetic backup output", encoding="utf-8")
            source.STORE.register_run_artifact(
                source_user["id"], str(run_dir), workflow="W3", case_id=case["id"], source_action="workflow.run"
            )
            source.RUN_LOG_PATH.write_text(
                json.dumps({"action": "workflow.run", "user_id": source_user["id"], "case_id": case["id"]}) + "\n",
                encoding="utf-8",
            )
            status, _headers, body = source.handle_workspace(source_user, {"action": "export"})
            if status != 200:
                raise AssertionError("workspace export failed")
            export_payload = _response_body((status, _headers, body))
            backup_path = Path(export_payload["output_path"])
            backup_bytes = backup_path.read_bytes()

            with temp_workbench() as (fresh, fresh_root):
                fresh_user = _new_user(fresh, "release.restore", "restore-pass-123")
                status, _headers, body = fresh.handle_workspace(
                    fresh_user,
                    {"action": "restore", "backup_base64": base64.b64encode(backup_bytes).decode("ascii")},
                )
                if status != 200:
                    raise AssertionError("restore into independent temp root failed")
                restored_cases = fresh.STORE.list_cases(fresh_user["id"])
                restored_uploads = fresh.STORE.list_uploads(fresh_user["id"])
                restored_runs = fresh.STORE.list_run_artifacts(fresh_user["id"])
                if not restored_cases or restored_cases[0]["client_code"] != "BK":
                    raise AssertionError("restored case missing")
                if not restored_uploads or not Path(restored_uploads[0]["stored_path"]).is_file():
                    raise AssertionError("restored upload missing")
                if not restored_runs or not Path(restored_runs[0]["run_dir"]).is_dir():
                    raise AssertionError("restored run directory missing")

        return AcceptanceResult(
            "local-backup-restore",
            "SQLite 逻辑数据与运行/上传目录独立空目录恢复",
            PASS,
            "Existing workspace export restored a synthetic case, upload, and run into a fresh temp root.",
            scope="baseline",
        )
    except Exception as exc:
        return AcceptanceResult(
            "local-backup-restore",
            "SQLite 逻辑数据与运行/上传目录独立空目录恢复",
            ERROR,
            _safe_error(exc),
            scope="baseline",
        )


def _source_text(*relative_paths):
    return "\n".join(
        (ROOT / relative_path).read_text(encoding="utf-8")
        for relative_path in relative_paths
        if (ROOT / relative_path).is_file()
    )


def check_document_editor_integration():
    required = {
        "document contract": ROOT / "docs" / "contracts" / "web-document-contract-2026-09-09.md",
        "browser document module": WEB_ROOT / "document-editor.js",
        "document persistence module": ROOT / "scripts" / "workbench_documents.py",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        return AcceptanceResult(
            "new-document-editor",
            "单一 Word 当前状态、编辑/自动保存/撤销重做/下载",
            MISSING,
            "Not integrated at baseline; missing " + ", ".join(missing) + ".",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-document-editor",
        "单一 Word 当前状态、编辑/自动保存/撤销重做/下载",
        UNVERIFIED,
        "Modules and contract exist, but E2E editor save/reopen/overwrite confirmation has not run in this worktree.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_smart_continuation_integration():
    source = _source_text("web-workbench/app.js", "web-workbench/index.html")
    markers = ("compositionstart", "compositionend", "keydown", "Tab", "Escape")
    missing = [marker for marker in markers if marker not in source]
    if missing:
        return AcceptanceResult(
            "new-smart-continuation",
            "智能续写节流、Tab/Esc、中文输入法组合态与取消",
            MISSING,
            "Not integrated at baseline; source markers absent: " + ", ".join(missing) + ".",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-smart-continuation",
        "智能续写节流、Tab/Esc、中文输入法组合态与取消",
        UNVERIFIED,
        "Source markers exist, but IME composition, cancellation, expiry, and failure-isolation E2E has not run.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_chat_ui_boundary():
    html = _source_text("web-workbench/index.html", "web-workbench/app.js")
    forbidden = ["id=\"jsonPane\"", "id=\"checksPane\"", "id=\"dryRunToggle\"", "Token", "diagnostic"]
    present = [marker for marker in forbidden if marker in html]
    if present:
        return AcceptanceResult(
            "new-chat-ui-boundary",
            "咨询师聊天工作台与隐藏工程诊断",
            MISSING,
            "Current UI still exposes engineering surfaces: " + ", ".join(present) + ".",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-chat-ui-boundary",
        "咨询师聊天工作台与隐藏工程诊断",
        UNVERIFIED,
        "Static surface is clean; browser rendering and failure/retry interaction have not run.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_controlled_account_flow():
    source = _source_text("scripts/web_workbench.py", "scripts/workbench_store.py")
    has_invite_guard = "WORKBENCH_SIGNUP_INVITE_CODE" in source and "handle_signup" in source
    has_admin_invite_surface = bool(
        re.search(r"(?:/api/)?admin|invite[_ -]?(?:user|account)", source, flags=re.IGNORECASE)
    )
    if has_invite_guard and has_admin_invite_surface:
        return AcceptanceResult(
            "new-controlled-accounts",
            "管理员创建/邀请账号与恢复路径",
            UNVERIFIED,
            "Invite guard is present, but the administrator-controlled account lifecycle has not been exercised end to end.",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-controlled-accounts",
        "管理员创建/邀请账号与恢复路径",
        MISSING,
        "Baseline only disables public signup or validates an invite code; no administrator account-management flow is integrated.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_usage_and_operator_export():
    source = _source_text("scripts/run_agent.py", "scripts/web_workbench.py")
    raw_usage_present = "response_json[\"usage\"]" in source or "response_json.get(\"usage\")" in source
    normalized_fields_present = all(
        marker in source for marker in ("prompt_tokens", "completion_tokens", "total_tokens")
    )
    export_present = bool(re.search(r"CSV|csv|usage.*export|export.*usage", source, flags=re.IGNORECASE))
    if raw_usage_present and normalized_fields_present and export_present:
        return AcceptanceResult(
            "new-usage-operator-export",
            "usage 标准化与单一个案运营导出",
            UNVERIFIED,
            "Usage/export code markers exist, but single-case authorization and redacted JSON/CSV output have not run.",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-usage-operator-export",
        "usage 标准化与单一个案运营导出",
        MISSING,
        "Raw provider usage is retained, but standardized fields and a redacted single-case operator export are not integrated.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_target_environment():
    return AcceptanceResult(
        "target-mainland-deployment",
        "中国大陆服务器、域名、HTTPS、受控账号与监测",
        UNVERIFIED,
        "No target cloud resource, domain, certificate, or monitoring endpoint was selected or deployed; Render is reference only.",
        scope="target",
        evidence_type="target-evidence",
    )


def check_target_durable_storage():
    return AcceptanceResult(
        "target-durable-storage",
        "SQLite/运行/上传一致性备份与恢复演练",
        UNVERIFIED,
        "Local logical backup/restore passed, but production SQLite plus run/upload snapshot and independent restore are unverified.",
        scope="target",
        evidence_type="target-evidence",
    )


def run_acceptance(mode="release"):
    scopes = scopes_for_mode(mode)
    results = [
        check_local_main_flow(),
        check_local_isolation(),
        check_local_failure_modes(),
        check_local_backup_restore(),
    ]
    if "new" in scopes:
        results.extend(
            [
                check_document_editor_integration(),
                check_smart_continuation_integration(),
                check_chat_ui_boundary(),
                check_controlled_account_flow(),
                check_usage_and_operator_export(),
            ]
        )
    if "target" in scopes:
        results.extend([check_target_environment(), check_target_durable_storage()])
    return AcceptanceReport(results)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the synthetic local Web release-acceptance gate.")
    parser.add_argument(
        "--mode",
        choices=tuple(SCOPES_BY_MODE),
        default="release",
        help="baseline, local A/B/C integration, or the full release gate (default: release)",
    )
    parser.add_argument("--json", action="store_true", dest="as_json", help="emit machine-readable JSON")
    args = parser.parse_args(argv)
    report = run_acceptance(args.mode)
    print(report.render_json() if args.as_json else report.render_text())
    return report.exit_code(args.mode)


class ReleaseAcceptanceUtilityTest(unittest.TestCase):
    def test_static_readiness_result_cannot_claim_pass(self):
        with self.assertRaisesRegex(ValueError, "static readiness"):
            AcceptanceResult(
                "frontend",
                "Frontend readiness",
                PASS,
                "markers found",
                evidence_type="static-readiness",
            )

    def test_integration_mode_excludes_target_environment(self):
        self.assertEqual(scopes_for_mode("integration"), ("baseline", "new"))

    def test_release_gate_blocks_missing_and_unverified_results(self):
        report = AcceptanceReport(
            [
                AcceptanceResult("local", "Local flow", "PASS", "synthetic flow"),
                AcceptanceResult("editor", "Document editor", "MISSING", "module absent"),
                AcceptanceResult("target", "Target deployment", "UNVERIFIED", "no target"),
            ]
        )

        self.assertEqual(report.exit_code("baseline"), 0)
        self.assertEqual(report.exit_code("release"), 2)

    def test_report_text_keeps_status_and_evidence_visible(self):
        report = AcceptanceReport(
            [AcceptanceResult("case", "Case flow", "PASS", "run-1 reopened")]
        )

        rendered = report.render_text()

        self.assertIn("PASS", rendered)
        self.assertIn("run-1 reopened", rendered)


if __name__ == "__main__":
    raise SystemExit(main())
