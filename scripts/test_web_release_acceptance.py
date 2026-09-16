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
import csv
import io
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
import zipfile
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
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


_PRODUCT_PATH_KEYS = frozenset(
    {
        "run_dir",
        "run_name",
        "output_path",
        "stored_path",
        "check_path",
        "report_path",
        "mapping_path",
        "local_path",
        "path",
    }
)


def _assert_no_product_paths(value, label):
    """Reject server-local path fields in product responses."""

    if isinstance(value, dict):
        leaked = sorted(_PRODUCT_PATH_KEYS.intersection(value))
        if leaked:
            raise AssertionError(f"{label} exposed server path fields: {leaked}")
        for nested in value.values():
            _assert_no_product_paths(nested, label)
    elif isinstance(value, (list, tuple)):
        for nested in value:
            _assert_no_product_paths(nested, label)


def _require_opaque_run_id(value, label):
    if not isinstance(value, str):
        raise AssertionError(f"{label} must contain an opaque run_id")
    run_id = str(value or "").strip()
    if (
        not run_id
        or run_id != str(value).strip()
        or run_id in {".", ".."}
        or "/" in run_id
        or "\\" in run_id
        or ":" in run_id
    ):
        raise AssertionError(f"{label} must contain an opaque run_id")
    return run_id


def _require_product_run_id(payload, label):
    if not isinstance(payload, dict):
        raise AssertionError(f"{label} is not a product response with run_id")
    run_id = _require_opaque_run_id(payload.get("run_id"), label)
    _assert_no_product_paths(payload, label)
    return run_id


def _fixture_run_dir(module, run_id):
    """Resolve a test-known run_id below the fixture's run root only."""

    run_id = _require_opaque_run_id(run_id, "fixture run_id")
    root = Path(module.RUN_ROOT).resolve()
    candidate = (root / run_id).resolve()
    if candidate.parent != root:
        raise AssertionError("fixture run_id escaped the known RUN_ROOT")
    return candidate


def _require_workspace_download(payload):
    if not isinstance(payload, dict):
        raise AssertionError("workspace export has no download_url")
    download_url = str(payload.get("download_url") or "").strip()
    if not download_url or not download_url.startswith("/") or "\\" in download_url:
        raise AssertionError("workspace export has no service-generated download_url")
    _require_product_run_id(payload, "workspace export")
    return download_url


def _safe_error(exc, root=None):
    detail = str(exc).splitlines()[0][:180] or type(exc).__name__
    if root:
        detail = detail.replace(str(root), "<temp>")
    return f"{type(exc).__name__}: {detail}"


def _docx_text(body):
    """Read visible text from a downloaded DOCX without trusting its producer."""

    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        document_xml = archive.read("word/document.xml")
    root = ET.fromstring(document_xml)
    word_text = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"
    return "".join(node.text or "" for node in root.iter(word_text))


def _docx_xml(body):
    with zipfile.ZipFile(io.BytesIO(body)) as archive:
        return archive.read("word/document.xml").decode("utf-8")


def _canonical_block_texts(blocks):
    texts = []

    def append_runs(runs):
        text = "".join(str(run.get("text") or "") for run in runs if isinstance(run, dict))
        if text:
            texts.append(text)

    for block in blocks or []:
        if not isinstance(block, dict):
            continue
        block_type = block.get("type")
        if block_type in {"paragraph", "heading"}:
            append_runs(block.get("runs") or [])
        elif block_type == "list":
            for item in block.get("items") or []:
                append_runs(item)
        elif block_type == "table":
            for row in block.get("rows") or []:
                for cell in row:
                    append_runs(cell)
    return texts


def _assert_docx_contains_document_blocks(body, blocks, label):
    """Verify canonical block text and structural OOXML survived DOCX rendering."""

    xml = _docx_xml(body)
    visible_text = _docx_text(body)
    for expected_text in _canonical_block_texts(blocks):
        if expected_text not in visible_text:
            raise AssertionError(f"{label} missing canonical text: {expected_text}")

    block_types = {block.get("type") for block in (blocks or []) if isinstance(block, dict)}
    if "heading" in block_types:
        for block in blocks:
            if not isinstance(block, dict) or block.get("type") != "heading":
                continue
            style = f'Heading{block.get("level", 1)}'
            if not re.search(rf'<w:pStyle\s[^>]*w:val="{re.escape(style)}"', xml):
                raise AssertionError(f"{label} missing heading structure: {style}")
    if "list" in block_types and "ListParagraph" not in xml:
        raise AssertionError(f"{label} missing list structure")
    if "table" in block_types and not re.search(r"<w:tbl(?:\s|>)", xml):
        raise AssertionError(f"{label} missing table structure")


def _require_exact_keys(value, expected, label):
    actual = set(value) if isinstance(value, dict) else set()
    expected = set(expected)
    if actual != expected:
        raise AssertionError(
            f"{label} has unexpected keys: missing={sorted(expected - actual)}, "
            f"extra={sorted(actual - expected)}"
        )


def _assert_no_sensitive_values(value, sensitive_values, label):
    if isinstance(value, bytes):
        rendered_values = [value.decode("utf-8", errors="replace")]
    elif isinstance(value, str):
        rendered_values = [value]
    else:
        rendered_values = []

        def collect(item):
            if isinstance(item, dict):
                for key, nested in item.items():
                    rendered_values.append(str(key))
                    collect(nested)
            elif isinstance(item, (list, tuple)):
                for nested in item:
                    collect(nested)
            elif item is not None:
                rendered_values.append(str(item))

        collect(value)
    for sensitive in sensitive_values:
        needle = str(sensitive or "")
        if needle and any(needle in rendered for rendered in rendered_values):
            raise AssertionError(f"{label} exposed a forbidden sensitive value")


@contextmanager
def temp_workbench():
    """Load the existing service with all mutable roots redirected to a temp tree."""

    source_path = (ROOT / "scripts" / "web_workbench.py").resolve()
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


def _new_user(module, username, password, role="counselor"):
    return module.STORE.create_user(username, password, role=role)


def scopes_for_mode(mode):
    try:
        return SCOPES_BY_MODE[mode]
    except KeyError as exc:
        raise ValueError(f"Unknown acceptance mode: {mode}") from exc


def _login(client, username, password):
    response = client.request(
        "POST", "/api/login", {"username": username, "password": password}
    )
    if response[0] != 200 or response[1].get("status") != "success":
        raise AssertionError(f"login failed for synthetic account {username}")
    return response[1]


def _document_url(run_id, download=False):
    route = "/api/documents/download" if download else "/api/documents"
    return f"{route}?{urllib.parse.urlencode({'run_id': run_id})}"


def _canonical_document(document, blocks):
    return {
        "schema": document["schema"],
        "document_id": document["document_id"],
        "revision": document["revision"],
        "updated_at": document["updated_at"],
        "template_ref": document.get("template_ref"),
        "blocks": blocks,
    }


def _document_text(document):
    return json.dumps(document.get("blocks", []), ensure_ascii=False)


def _login(client, username, password):
    status, payload, _headers, _body = client.request(
        "POST", "/api/login", {"username": username, "password": password}
    )
    if status != 200 or payload.get("status") != "success":
        raise AssertionError(f"login failed for {username}: status={status}")
    return payload


def _document_url(run_id, download=False):
    route = "/api/documents/download" if download else "/api/documents"
    return f"{route}?{urllib.parse.urlencode({'run_id': run_id})}"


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
                    run_id = _require_product_run_id(run_payload, "AUTO run response")
                    if not run_payload.get("docx", {}).get("download_url"):
                        raise AssertionError("Word artifact was not exposed")

                    status, _download_payload, _headers, body = client.request(
                        "GET", run_payload["docx"]["download_url"]
                    )
                    if status != 200 or body != b"synthetic-docx":
                        raise AssertionError("Word download failed")

                    status, history, _headers, _body = client.request(
                        "POST", "/api/runs", {"action": "detail", "run_id": run_id}
                    )
                    history_run_id = _require_product_run_id(history, "history detail response")
                    if status != 200 or history_run_id != run_id or history.get("clean_output") != run_payload.get("clean_output"):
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
                    run_id = _require_product_run_id(run_payload, "owner run response")

                    status, _payload, _headers, _body = other_client.request(
                        "POST", "/api/cases", {"action": "detail", "case_id": case_id}
                    )
                    if status not in {403, 404}:
                        violations.append(f"foreign case detail status={status}")

                    status, _payload, _headers, _body = other_client.request(
                        "POST", "/api/runs", {"action": "detail", "run_id": run_id}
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
            run_id = "synthetic-render-failure"
            run_dir = _fixture_run_dir(module, run_id)
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("text must survive render failure", encoding="utf-8")
            (run_dir / "structured_output.json").write_text('{"workflow":"W3"}', encoding="utf-8")
            metadata = {"status": "success", "usage": {"prompt_tokens": 4, "completion_tokens": 3, "total_tokens": 7}}
            (run_dir / "metadata.json").write_text(json.dumps(metadata), encoding="utf-8")
            module.STORE.register_run_artifact(user["id"], str(run_dir), workflow="W3", case_id=case["id"])
            with patch.object(module, "render_docx", return_value={"status": "FAIL", "message": "synthetic render failure"}):
                status, _headers, _body = module.handle_render_docx(
                    {"run_id": run_id, "user_id": user["id"]}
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
            source.STORE.store_upload(
                source_user["id"],
                "synthetic.txt",
                base64.b64encode(b"synthetic upload").decode("ascii"),
                content_type="text/plain",
                case_id=case["id"],
            )
            run_dir = _fixture_run_dir(source, "synthetic-backup-run")
            run_dir.mkdir(parents=True)
            (run_dir / "clean_output.md").write_text("synthetic backup output", encoding="utf-8")
            source.STORE.register_run_artifact(
                source_user["id"], str(run_dir), workflow="W3", case_id=case["id"], source_action="workflow.run"
            )
            source.RUN_LOG_PATH.write_text(
                json.dumps({"action": "workflow.run", "user_id": source_user["id"], "case_id": case["id"]}) + "\n",
                encoding="utf-8",
            )
            with running_server(source) as source_base_url:
                source_client = HttpClient(source_base_url)
                _login(source_client, source_user["username"], "backup-pass-123")
                status, export_payload, _headers, _body = source_client.request(
                    "POST", "/api/workspace", {"action": "export"}
                )
                if status != 200:
                    raise AssertionError("workspace export failed")
                backup_url = _require_workspace_download(export_payload)
                status, _download_payload, _headers, backup_bytes = source_client.request(
                    "GET", backup_url
                )
                if status != 200 or not backup_bytes:
                    raise AssertionError("workspace backup download failed")

            with temp_workbench() as (fresh, fresh_root):
                fresh_user = _new_user(fresh, "release.restore", "restore-pass-123")
                with running_server(fresh) as fresh_base_url:
                    fresh_client = HttpClient(fresh_base_url)
                    _login(fresh_client, fresh_user["username"], "restore-pass-123")
                    status, _restore_payload, _headers, _body = fresh_client.request(
                        "POST",
                        "/api/workspace",
                        {
                            "action": "restore",
                            "backup_base64": base64.b64encode(backup_bytes).decode("ascii"),
                        },
                    )
                    if status != 200:
                        raise AssertionError("restore into independent temp root failed")

                    status, restored_cases_payload, _headers, _body = fresh_client.request(
                        "POST", "/api/cases", {"action": "list"}
                    )
                    _assert_no_product_paths(restored_cases_payload, "restored cases response")
                    restored_cases = restored_cases_payload.get("cases") or []
                    restored_case = next(
                        (item for item in restored_cases if item.get("client_code") == "BK"), None
                    )
                    if status != 200 or not restored_case:
                        raise AssertionError("restored case missing")

                    status, restored_uploads_payload, _headers, _body = fresh_client.request(
                        "POST", "/api/uploads", {"case_id": restored_case["id"]}
                    )
                    _assert_no_product_paths(restored_uploads_payload, "restored uploads response")
                    restored_uploads = restored_uploads_payload.get("uploads") or []
                    if status != 200 or not restored_uploads:
                        raise AssertionError("restored upload missing")
                    upload_root = fresh.user_upload_root(fresh_user["id"]) / f"case-{restored_case['id']}"
                    upload_files = list(upload_root.glob("*-synthetic.txt"))
                    if len(upload_files) != 1 or upload_files[0].read_bytes() != b"synthetic upload":
                        raise AssertionError("restored upload file missing")

                    status, restored_runs_payload, _headers, _body = fresh_client.request(
                        "POST", "/api/runs", {"action": "list", "case_id": restored_case["id"]}
                    )
                    _assert_no_product_paths(restored_runs_payload, "restored runs response")
                    restored_runs = restored_runs_payload.get("runs") or []
                    restored_run = next(
                        (item for item in restored_runs if item.get("workflow") == "W3"), None
                    )
                    restored_run_id = _require_opaque_run_id(
                        (restored_run or {}).get("run_id"), "restored run"
                    )
                    restored_run_dir = _fixture_run_dir(fresh, restored_run_id)
                    if status != 200 or not restored_run_dir.is_dir():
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


def check_document_service_integration():
    required = {
        "document contract": ROOT / "docs" / "contracts" / "web-document-contract-2026-09-09.md",
        "service contract": ROOT / "docs" / "contracts" / "web-service-contract-2026-09-09.md",
        "document persistence module": ROOT / "scripts" / "workbench_documents.py",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        return AcceptanceResult(
            "new-document-service",
            "当前 Word 初始化、并发保存、重生成、下载与生命周期",
            MISSING,
            "Not integrated at baseline; missing " + ", ".join(missing) + ".",
            scope="new",
            evidence_type="static-readiness",
        )

    try:
        with patch.dict(
            os.environ,
            {"WORKBENCH_ALLOW_SIGNUP": "false", "WORKBENCH_SIGNUP_INVITE_CODE": ""},
            clear=False,
        ):
            with temp_workbench() as (module, temp_root):
                required_handlers = (
                    "handle_document_get",
                    "handle_documents",
                    "handle_document_download",
                )
                if any(not hasattr(module, name) for name in required_handlers):
                    return AcceptanceResult(
                        "new-document-service",
                        "当前 Word 初始化、并发保存、重生成、下载与生命周期",
                        MISSING,
                        "Document HTTP handlers are not integrated.",
                        scope="new",
                        evidence_type="static-readiness",
                    )

                owner = _new_user(module, "document.owner", "document-pass-123")
                other = _new_user(module, "document.other", "document-pass-456")
                case = module.STORE.create_case(
                    owner["id"], "Document acceptance", client_code="DOC-E2E"
                )
                run_id = "document-behavior-run"
                run_dir = _fixture_run_dir(module, run_id)
                run_dir.mkdir(parents=True)
                (run_dir / "clean_output.md").write_text(
                    "# 初始化咨询记录\n\n初始化文本。\n\n- 初始事项\n",
                    encoding="utf-8",
                )
                module.STORE.register_run_artifact(
                    owner["id"],
                    str(run_dir),
                    workflow="W3",
                    case_id=case["id"],
                    source_action="workflow.run",
                )
                with running_server(module) as base_url:
                    owner_client = HttpClient(base_url)
                    competing_client = HttpClient(base_url)
                    other_client = HttpClient(base_url)
                    _login(owner_client, owner["username"], "document-pass-123")
                    _login(competing_client, owner["username"], "document-pass-123")
                    _login(other_client, other["username"], "document-pass-456")

                    status, first_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(run_id)
                    )
                    if status != 200:
                        raise AssertionError(f"document initialization status={status}")
                    initial = first_payload.get("document") or {}
                    if initial.get("revision") != 1 or "初始化文本" not in _document_text(initial):
                        raise AssertionError("trusted clean text did not initialize revision 1")

                    status, second_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(run_id)
                    )
                    if status != 200 or second_payload.get("document", {}).get("revision") != 1:
                        raise AssertionError("document initialization was not idempotent")

                    foreign_status, foreign_payload, _headers, _body = other_client.request(
                        "GET", _document_url(run_id)
                    )
                    if foreign_status != 404 or foreign_payload.get("code") != "document_not_found":
                        raise AssertionError("foreign account could read current document")

                    barrier = threading.Barrier(2)

                    def concurrent_save(client, text):
                        candidate = _canonical_document(
                            initial,
                            [{"type": "paragraph", "runs": [{"text": text, "marks": []}]}],
                        )
                        barrier.wait(timeout=5)
                        return client.request(
                            "POST",
                            "/api/documents",
                            {
                                "action": "save",
                                "run_id": run_id,
                                "revision": 1,
                                "document": candidate,
                            },
                        )

                    with ThreadPoolExecutor(max_workers=2) as executor:
                        futures = [
                            executor.submit(concurrent_save, owner_client, "并发修改甲"),
                            executor.submit(concurrent_save, competing_client, "并发修改乙"),
                        ]
                        concurrent_results = [future.result(timeout=8) for future in futures]
                    if sorted(result[0] for result in concurrent_results) != [200, 409]:
                        raise AssertionError(
                            "same-revision concurrent saves did not yield one success and one conflict"
                        )
                    conflict = next(result[1] for result in concurrent_results if result[0] == 409)
                    if conflict.get("code") != "document_revision_conflict":
                        raise AssertionError("concurrent save returned the wrong conflict code")

                    status, current_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(run_id)
                    )
                    current = current_payload.get("document") or {}
                    if status != 200 or current.get("revision") != 2:
                        raise AssertionError("winning concurrent save was not revision 2")
                    if not any(text in _document_text(current) for text in ("并发修改甲", "并发修改乙")):
                        raise AssertionError("winning concurrent text was not retained")
                    if (conflict.get("document") or {}).get("revision") != 2:
                        raise AssertionError("conflict response did not expose the latest revision")

                    final_text = "验收修改后的当前文本"
                    final_blocks = [
                        {
                            "type": "heading",
                            "level": 1,
                            "runs": [{"text": "当前咨询记录", "marks": ["bold"]}],
                        },
                        {
                            "type": "paragraph",
                            "runs": [
                                {"text": final_text, "marks": []},
                                {"text": "（已复核）", "marks": ["bold", "italic"]},
                            ],
                        },
                        {
                            "type": "list",
                            "ordered": False,
                            "items": [[{"text": "当前事项", "marks": []}]],
                        },
                        {
                            "type": "table",
                            "rows": [
                                [[{"text": "字段", "marks": ["bold"]}]],
                                [[{"text": "当前值", "marks": []}]],
                            ],
                        },
                    ]
                    final_candidate = _canonical_document(current, final_blocks)
                    status, saved_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/documents",
                        {
                            "action": "save",
                            "run_id": run_id,
                            "revision": current["revision"],
                            "document": final_candidate,
                        },
                    )
                    saved = saved_payload.get("document") or {}
                    if status != 200 or saved.get("revision") != 3:
                        raise AssertionError("final canonical document save failed")

                    status, history_payload, _headers, _body = owner_client.request(
                        "POST", "/api/runs", {"action": "detail", "run_id": run_id}
                    )
                    history_run_id = _require_product_run_id(history_payload, "document history response")
                    if status != 200 or history_run_id != run_id:
                        raise AssertionError("history detail did not return the opaque run_id")
                    status, reopened_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(history_payload["run_id"])
                    )
                    if status != 200 or final_text not in _document_text(
                        reopened_payload.get("document") or {}
                    ):
                        raise AssertionError("history reopen did not load current document state")

                    status, confirm_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/documents",
                        {"action": "regenerate", "run_id": run_id, "revision": saved["revision"]},
                    )
                    if (
                        status != 409
                        or confirm_payload.get("code")
                        != "document_overwrite_confirmation_required"
                    ):
                        raise AssertionError("regeneration did not require explicit overwrite confirmation")
                    status, unchanged_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(run_id)
                    )
                    unchanged = unchanged_payload.get("document") or {}
                    if (
                        status != 200
                        or unchanged.get("revision") != saved["revision"]
                        or final_text not in _document_text(unchanged)
                    ):
                        raise AssertionError("rejected regeneration changed current text")

                    status, regenerated_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/documents",
                        {
                            "action": "regenerate",
                            "run_id": run_id,
                            "revision": saved["revision"],
                            "confirm_overwrite": True,
                        },
                    )
                    if (
                        status != 200
                        or regenerated_payload.get("render", {}).get("status") != PASS
                        or regenerated_payload.get("document", {}).get("docx_available") is not True
                    ):
                        raise AssertionError("confirmed regeneration did not render the current document")

                    status, _payload, download_headers, docx_body = owner_client.request(
                        "GET", _document_url(run_id, download=True)
                    )
                    if status != 200 or "wordprocessingml.document" not in download_headers.get(
                        "Content-Type", ""
                    ):
                        raise AssertionError("current Word download failed")
                    _assert_docx_contains_document_blocks(
                        docx_body, final_blocks, "current Word download"
                    )
                    downloaded_text = _docx_text(docx_body)
                    if final_text not in downloaded_text or "初始化文本" in downloaded_text:
                        raise AssertionError("downloaded Word was not rendered from the edited current state")

                    status, backup_payload, _headers, _body = owner_client.request(
                        "POST", "/api/workspace", {"action": "export"}
                    )
                    if status != 200:
                        raise AssertionError("workspace backup did not produce a bundle")
                    backup_url = _require_workspace_download(backup_payload)
                    status, _download_payload, _headers, backup_bytes = owner_client.request(
                        "GET", backup_url
                    )
                    if status != 200 or not backup_bytes:
                        raise AssertionError("workspace backup download failed")

                    status, _delete_payload, _headers, _body = owner_client.request(
                        "POST", "/api/cases", {"action": "delete", "case_id": case["id"]}
                    )
                    if status != 200:
                        raise AssertionError("case deletion failed")
                    status, _payload, _headers, _body = owner_client.request(
                        "GET", _document_url(run_id)
                    )
                    if status != 404 or run_dir.exists():
                        raise AssertionError("case deletion left current document state accessible")

                    status, _restore_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/workspace",
                        {
                            "action": "restore",
                            "backup_base64": base64.b64encode(backup_bytes).decode("ascii"),
                        },
                    )
                    if status != 200:
                        raise AssertionError("workspace restore failed")
                    status, cases_payload, _headers, _body = owner_client.request(
                        "POST", "/api/cases", {"action": "list"}
                    )
                    restored_case = next(
                        (
                            item
                            for item in cases_payload.get("cases", [])
                            if item.get("client_code") == "DOC-E2E"
                        ),
                        None,
                    )
                    if status != 200 or not restored_case:
                        raise AssertionError("restored document case was not listed")
                    status, runs_payload, _headers, _body = owner_client.request(
                        "POST",
                        "/api/runs",
                        {"action": "list", "case_id": restored_case["id"]},
                    )
                    _assert_no_product_paths(runs_payload, "restored document runs response")
                    restored_run = next(
                        (item for item in runs_payload.get("runs", []) if item.get("workflow") == "W3"),
                        None,
                    )
                    restored_run_id = _require_opaque_run_id(
                        (restored_run or {}).get("run_id"), "restored document run"
                    )
                    if status != 200 or restored_run_id == run_id:
                        raise AssertionError("restore did not register a new opaque run_id")

                    status, restored_payload, _headers, _body = owner_client.request(
                        "GET", _document_url(restored_run_id)
                    )
                    restored_document = restored_payload.get("document") or {}
                    if (
                        status != 200
                        or restored_document.get("revision") != saved["revision"]
                        or final_text not in _document_text(restored_document)
                    ):
                        raise AssertionError("restore did not preserve current document revision and text")
                    status, _payload, _headers, restored_docx = owner_client.request(
                        "GET", _document_url(restored_run_id, download=True)
                    )
                    _assert_docx_contains_document_blocks(
                        restored_docx, final_blocks, "restored Word download"
                    )
                    if status != 200 or final_text not in _docx_text(restored_docx):
                        raise AssertionError("restored current Word download did not contain edited text")

                    foreign_status, foreign_payload, _headers, _body = other_client.request(
                        "GET", _document_url(restored_run_id)
                    )
                    if foreign_status != 404 or foreign_payload.get("code") != "document_not_found":
                        raise AssertionError("foreign account could read restored document")
                    foreign_status, _payload, _headers, _body = other_client.request(
                        "GET", _document_url(restored_run_id, download=True)
                    )
                    if foreign_status != 404:
                        raise AssertionError("foreign account could download restored document")
                    foreign_status, _payload, _headers, _body = other_client.request(
                        "POST",
                        "/api/documents",
                        {
                            "action": "save",
                            "run_id": restored_run_id,
                            "revision": restored_document["revision"],
                            "document": _canonical_document(
                                restored_document,
                                [
                                    {
                                        "type": "paragraph",
                                        "runs": [{"text": "foreign overwrite", "marks": []}],
                                    }
                                ],
                            ),
                        },
                    )
                    if foreign_status != 404:
                        raise AssertionError("foreign account could save restored document")

        return AcceptanceResult(
            "new-document-service",
            "当前 Word 初始化、并发保存、重生成、下载与生命周期",
            PASS,
            "Synthetic HTTP probe passed initialization, concurrent CAS, current-text DOCX rendering, history, backup/restore, deletion, and cross-account rejection.",
            scope="new",
        )
    except AssertionError as exc:
        return AcceptanceResult(
            "new-document-service",
            "当前 Word 初始化、并发保存、重生成、下载与生命周期",
            FAIL,
            _safe_error(exc),
            scope="new",
        )
    except Exception as exc:
        return AcceptanceResult(
            "new-document-service",
            "当前 Word 初始化、并发保存、重生成、下载与生命周期",
            ERROR,
            _safe_error(exc),
            scope="new",
        )


def check_document_editor_integration():
    required = {
        "document contract": ROOT / "docs" / "contracts" / "web-document-contract-2026-09-09.md",
        "browser document module": WEB_ROOT / "document-editor.js",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        return AcceptanceResult(
            "new-document-editor",
            "浏览器 Word 编辑、自动保存、撤销重做与窄屏抽屉",
            MISSING,
            "Not integrated at baseline; missing " + ", ".join(missing) + ".",
            scope="new",
            evidence_type="static-readiness",
        )
    return AcceptanceResult(
        "new-document-editor",
        "浏览器 Word 编辑、自动保存、撤销重做与窄屏抽屉",
        UNVERIFIED,
        "Browser module exists, but real-browser editing, IME, visibility, undo/redo, and responsive drawer behavior remain unverified.",
        scope="new",
        evidence_type="static-readiness",
    )


def check_smart_continuation_integration():
    source = _source_text(
        "web-workbench/app.js",
        "web-workbench/index.html",
        "web-workbench/completion.js",
    )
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
    try:
        with patch.dict(
            os.environ,
            {"WORKBENCH_ALLOW_SIGNUP": "false", "WORKBENCH_SIGNUP_INVITE_CODE": ""},
            clear=False,
        ):
            with temp_workbench() as (module, temp_root):
                required_handlers = ("handle_admin_users", "handle_recover")
                required_store_methods = (
                    "create_invitation",
                    "issue_recovery_token",
                    "consume_recovery_token",
                )
                if any(not hasattr(module, name) for name in required_handlers) or any(
                    not hasattr(module.STORE, name) for name in required_store_methods
                ):
                    return AcceptanceResult(
                        "new-controlled-accounts",
                        "管理员邀请失败重试、一次性消费与恢复会话轮换",
                        MISSING,
                        "Controlled administrator invitation and recovery handlers are not integrated.",
                        scope="new",
                        evidence_type="static-readiness",
                    )

                admin = _new_user(
                    module, "acceptance.operator", "operator-pass-123", role="admin"
                )
                counselor = _new_user(
                    module, "acceptance.counselor", "counselor-pass-123"
                )

                with running_server(module) as base_url:
                    admin_client = HttpClient(base_url)
                    counselor_client = HttpClient(base_url)
                    _login(admin_client, admin["username"], "operator-pass-123")
                    _login(counselor_client, counselor["username"], "counselor-pass-123")

                    status, _payload, _headers, _body = counselor_client.request(
                        "GET", "/api/admin/users"
                    )
                    if status != 403:
                        raise AssertionError("counselor could access administrator users endpoint")

                    status, invite_payload, _headers, _body = admin_client.request(
                        "POST",
                        "/api/admin/users",
                        {
                            "action": "invite",
                            "username": "acceptance.invited",
                            "role": "counselor",
                            "expires_in_hours": 24,
                        },
                    )
                    invitation = invite_payload.get("invite") or {}
                    invite_token = invitation.get("invite_token")
                    if status != 201 or not invite_token:
                        raise AssertionError("administrator invitation was not issued")
                    _require_exact_keys(
                        invitation,
                        {"username", "role", "invite_token", "expires_at"},
                        "invitation response",
                    )

                    signup_client = HttpClient(base_url)
                    status, _payload, _headers, _body = signup_client.request(
                        "POST",
                        "/api/signup",
                        {
                            "username": "acceptance.invited",
                            "password": "short",
                            "password_confirm": "short",
                            "invite_token": invite_token,
                        },
                    )
                    if status != 400:
                        raise AssertionError("invalid invited signup did not fail validation")

                    status, signup_payload, _headers, _body = signup_client.request(
                        "POST",
                        "/api/signup",
                        {
                            "username": "acceptance.invited",
                            "password": "invited-pass-123",
                            "password_confirm": "invited-pass-123",
                            "invite_token": invite_token,
                        },
                    )
                    if (
                        status != 200
                        or signup_payload.get("user", {}).get("username")
                        != "acceptance.invited"
                    ):
                        raise AssertionError("failed invited signup consumed the token before retry")

                    replay_client = HttpClient(base_url)
                    status, replay_payload, _headers, _body = replay_client.request(
                        "POST",
                        "/api/signup",
                        {
                            "username": "acceptance.invited",
                            "password": "replay-pass-123",
                            "password_confirm": "replay-pass-123",
                            "invite_token": invite_token,
                        },
                    )
                    if status != 403 or replay_payload.get("status") != "error":
                        raise AssertionError("consumed invitation was not rejected as a one-time token")

                    status, recovery_payload, _headers, _body = admin_client.request(
                        "POST",
                        "/api/admin/users",
                        {
                            "action": "issue_recovery",
                            "username": "acceptance.invited",
                            "expires_in_hours": 24,
                        },
                    )
                    recovery = recovery_payload.get("recovery") or {}
                    recovery_token = recovery.get("recovery_token")
                    if status != 201 or not recovery_token:
                        raise AssertionError("administrator recovery token was not issued")
                    _require_exact_keys(
                        recovery,
                        {"username", "recovery_token", "expires_at"},
                        "recovery response",
                    )

                    recovered_client = HttpClient(base_url)
                    status, recovered_payload, _headers, _body = recovered_client.request(
                        "POST",
                        "/api/recover",
                        {
                            "recovery_token": recovery_token,
                            "new_password": "recovered-pass-456",
                            "new_password_confirm": "recovered-pass-456",
                        },
                    )
                    if (
                        status != 200
                        or recovered_payload.get("user", {}).get("username")
                        != "acceptance.invited"
                    ):
                        raise AssertionError("recovery exchange did not create a new session")

                    status, _payload, _headers, _body = signup_client.request(
                        "POST", "/api/cases", {"action": "list"}
                    )
                    if status != 401:
                        raise AssertionError("password recovery did not invalidate the old session")

                    status, _payload, _headers, _body = replay_client.request(
                        "POST",
                        "/api/recover",
                        {
                            "recovery_token": recovery_token,
                            "new_password": "replayed-pass-789",
                            "new_password_confirm": "replayed-pass-789",
                        },
                    )
                    if status != 403:
                        raise AssertionError("recovery token could be consumed more than once")

                    old_password_client = HttpClient(base_url)
                    status, _payload, _headers, _body = old_password_client.request(
                        "POST",
                        "/api/login",
                        {
                            "username": "acceptance.invited",
                            "password": "invited-pass-123",
                        },
                    )
                    if status != 401:
                        raise AssertionError("old password remained valid after recovery")
                    status, session_payload, _headers, _body = recovered_client.request(
                        "GET", "/api/session"
                    )
                    if status != 200 or session_payload.get("authenticated") is not True:
                        raise AssertionError("recovery session was not authenticated")

        return AcceptanceResult(
            "new-controlled-accounts",
            "管理员邀请失败重试、一次性消费与恢复会话轮换",
            PASS,
            "Synthetic HTTP probe passed admin authorization, failed-signup retry, one-time invitation/recovery, password rotation, and old-session invalidation.",
            scope="new",
        )
    except AssertionError as exc:
        return AcceptanceResult(
            "new-controlled-accounts",
            "管理员邀请失败重试、一次性消费与恢复会话轮换",
            FAIL,
            _safe_error(exc),
            scope="new",
        )
    except Exception as exc:
        return AcceptanceResult(
            "new-controlled-accounts",
            "管理员邀请失败重试、一次性消费与恢复会话轮换",
            ERROR,
            _safe_error(exc),
            scope="new",
        )


def check_usage_and_operator_export():
    required = {
        "service contract": ROOT / "docs" / "contracts" / "web-service-contract-2026-09-09.md",
        "provider runner": ROOT / "scripts" / "run_agent.py",
    }
    missing = [label for label, path in required.items() if not path.is_file()]
    if missing:
        return AcceptanceResult(
            "new-usage-operator-export",
            "usage 别名/不可用值与单个案脱敏 JSON/CSV",
            MISSING,
            "Not integrated at baseline; missing " + ", ".join(missing) + ".",
            scope="new",
            evidence_type="static-readiness",
        )

    record_fields = {
        "run_id",
        "timestamp",
        "provider",
        "model",
        "workflow",
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "usage_status",
        "status",
        "latency_seconds",
    }
    totals_fields = {"input_tokens", "output_tokens", "total_tokens", "run_count"}

    try:
        with temp_workbench() as (module, temp_root):
            required_handlers = (
                "handle_case_usage",
                "handle_case_usage_export",
                "normalize_usage",
            )
            if any(not hasattr(module, name) for name in required_handlers):
                return AcceptanceResult(
                    "new-usage-operator-export",
                    "usage 别名/不可用值与单个案脱敏 JSON/CSV",
                    MISSING,
                    "Usage normalization and operator export handlers are not integrated.",
                    scope="new",
                    evidence_type="static-readiness",
                )

            admin = _new_user(module, "usage.operator", "operator-pass-123", role="admin")
            foreign_admin = _new_user(
                module, "usage.foreign", "foreign-pass-123", role="admin"
            )
            counselor = _new_user(
                module, "usage.counselor", "counselor-pass-123", role="counselor"
            )
            secret_key = "acceptance-secret-api-key"
            sensitive_prompt = "synthetic-private-prompt-material"
            sensitive_output = "synthetic-private-model-output"

            def register_usage_run(user_id, case_id, name, usage):
                run_dir = module.RUN_ROOT / name
                run_dir.mkdir(parents=True)
                metadata = {
                    "status": "success",
                    "provider": "deepseek",
                    "model": "deepseek-synthetic",
                    "workflow": "W3",
                    "latency_seconds": 1.25,
                    "usage": usage,
                    "api_key": secret_key,
                    "prompt": sensitive_prompt,
                    "raw_output": sensitive_output,
                    "path": str(run_dir),
                }
                (run_dir / "metadata.json").write_text(
                    json.dumps(metadata, ensure_ascii=False), encoding="utf-8"
                )
                module.STORE.register_run_artifact(
                    user_id,
                    str(run_dir),
                    workflow="W3",
                    case_id=case_id,
                    source_action="workflow.run",
                )
                return run_dir

            with running_server(module) as base_url:
                admin_client = HttpClient(base_url)
                foreign_admin_client = HttpClient(base_url)
                counselor_client = HttpClient(base_url)
                _login(admin_client, admin["username"], "operator-pass-123")
                _login(
                    foreign_admin_client,
                    foreign_admin["username"],
                    "foreign-pass-123",
                )
                _login(counselor_client, counselor["username"], "counselor-pass-123")

                status, own_case_payload, _headers, _body = admin_client.request(
                    "POST",
                    "/api/cases",
                    {"action": "create", "title": "Usage own case", "client_code": "USE-OWN"},
                )
                if status != 200:
                    raise AssertionError("administrator-owned usage case creation failed")
                own_case_id = own_case_payload["case"]["id"]

                status, foreign_case_payload, _headers, _body = foreign_admin_client.request(
                    "POST",
                    "/api/cases",
                    {
                        "action": "create",
                        "title": "Usage foreign case",
                        "client_code": "USE-FOREIGN",
                    },
                )
                if status != 200:
                    raise AssertionError("foreign administrator case creation failed")
                foreign_case_id = foreign_case_payload["case"]["id"]

                alias_run = register_usage_run(
                    admin["id"],
                    own_case_id,
                    "usage-prompt-alias",
                    {"prompt_tokens": 12, "completion_tokens": 3},
                )
                input_alias_run = register_usage_run(
                    admin["id"],
                    own_case_id,
                    "usage-input-alias",
                    {"input_tokens": 5, "output_tokens": 2, "total_tokens": 7},
                )
                unknown_run = register_usage_run(
                    admin["id"],
                    own_case_id,
                    "usage-unavailable",
                    {
                        "prompt_tokens": "999",
                        "completion_tokens": None,
                        "total_tokens": -7,
                        "mystery_tokens": 999,
                    },
                )
                register_usage_run(
                    foreign_admin["id"],
                    foreign_case_id,
                    "usage-foreign",
                    {"prompt_tokens": 50, "completion_tokens": 20, "total_tokens": 70},
                )

                status, _payload, _headers, _body = counselor_client.request(
                    "GET", f"/api/admin/cases/{own_case_id}/usage"
                )
                if status != 403:
                    raise AssertionError("non-admin account could read case usage")
                for foreign_path in (
                    f"/api/admin/cases/{foreign_case_id}/usage",
                    f"/api/admin/cases/{foreign_case_id}/usage/export?format=json",
                    f"/api/admin/cases/{foreign_case_id}/usage/export?format=csv",
                ):
                    status, _payload, _headers, _body = admin_client.request(
                        "GET", foreign_path
                    )
                    if status != 404:
                        raise AssertionError(
                            "administrator could read or export an unauthorized foreign case"
                        )

                status, usage_payload, _headers, _body = admin_client.request(
                    "GET", f"/api/admin/cases/{own_case_id}/usage"
                )
                if status != 200:
                    raise AssertionError(f"authorized case usage status={status}")
                _require_exact_keys(
                    usage_payload,
                    {"status", "scope", "case_id", "records", "totals"},
                    "usage JSON",
                )
                if usage_payload.get("scope") != "single_case" or usage_payload.get(
                    "case_id"
                ) != own_case_id:
                    raise AssertionError("usage response was not scoped to one case")
                _require_exact_keys(usage_payload.get("totals") or {}, totals_fields, "usage totals")
                records = usage_payload.get("records") or []
                if len(records) != 3:
                    raise AssertionError("usage response did not contain exactly the owned runs")
                for record in records:
                    _require_exact_keys(record, record_fields, "usage record")
                by_run = {record["run_id"]: record for record in records}
                alias_record = by_run.get(alias_run.name) or {}
                if (
                    alias_record.get("input_tokens") != 12
                    or alias_record.get("output_tokens") != 3
                    or alias_record.get("total_tokens") != 15
                    or alias_record.get("usage_status") != "available"
                ):
                    raise AssertionError("prompt/completion aliases were not normalized with derived total")
                input_alias_record = by_run.get(input_alias_run.name) or {}
                if (
                    input_alias_record.get("input_tokens") != 5
                    or input_alias_record.get("output_tokens") != 2
                    or input_alias_record.get("total_tokens") != 7
                    or input_alias_record.get("usage_status") != "available"
                ):
                    raise AssertionError("input/output aliases were not normalized")
                unknown_record = by_run.get(unknown_run.name) or {}
                if (
                    unknown_record.get("input_tokens") is not None
                    or unknown_record.get("output_tokens") is not None
                    or unknown_record.get("total_tokens") is not None
                    or unknown_record.get("usage_status") != "unavailable"
                ):
                    raise AssertionError("unknown usage values were coerced to token counts")
                if usage_payload.get("totals") != {
                    "input_tokens": 17,
                    "output_tokens": 5,
                    "total_tokens": 22,
                    "run_count": 3,
                }:
                    raise AssertionError("usage totals included unavailable or foreign records")

                sensitive_values = [
                    secret_key,
                    sensitive_prompt,
                    sensitive_output,
                    str(temp_root),
                    str(alias_run),
                    str(input_alias_run),
                    str(unknown_run),
                    "mystery_tokens",
                ]
                _assert_no_sensitive_values(usage_payload, sensitive_values, "usage JSON")

                status, export_payload, _headers, _body = admin_client.request(
                    "GET", f"/api/admin/cases/{own_case_id}/usage/export?format=json"
                )
                if status != 200:
                    raise AssertionError("usage JSON export failed")
                _require_exact_keys(
                    export_payload,
                    {"status", "scope", "case_id", "records", "totals", "exported_at"},
                    "usage JSON export",
                )
                _require_exact_keys(
                    export_payload.get("totals") or {},
                    totals_fields,
                    "usage JSON export totals",
                )
                for record in export_payload.get("records") or []:
                    _require_exact_keys(record, record_fields, "usage JSON export record")
                if (
                    export_payload.get("records") != usage_payload.get("records")
                    or export_payload.get("totals") != usage_payload.get("totals")
                ):
                    raise AssertionError("usage JSON export did not match the authorized summary")
                _assert_no_sensitive_values(
                    export_payload, sensitive_values, "usage JSON export"
                )

                status, _payload, csv_headers, csv_body = admin_client.request(
                    "GET", f"/api/admin/cases/{own_case_id}/usage/export?format=csv"
                )
                if status != 200 or "text/csv" not in csv_headers.get("Content-Type", ""):
                    raise AssertionError("usage CSV export failed")
                csv_text = csv_body.decode("utf-8-sig")
                reader = csv.DictReader(io.StringIO(csv_text))
                csv_rows = list(reader)
                if reader.fieldnames != [
                    "run_id",
                    "timestamp",
                    "provider",
                    "model",
                    "workflow",
                    "input_tokens",
                    "output_tokens",
                    "total_tokens",
                    "usage_status",
                    "status",
                    "latency_seconds",
                ]:
                    raise AssertionError("usage CSV columns did not match the contract whitelist")
                if {row.get("run_id") for row in csv_rows} != {
                    alias_run.name,
                    input_alias_run.name,
                    unknown_run.name,
                }:
                    raise AssertionError("usage CSV included foreign or omitted owned runs")
                csv_unknown = next(
                    (row for row in csv_rows if row.get("run_id") == unknown_run.name), None
                )
                if not csv_unknown or any(
                    csv_unknown.get(field) not in {"", None}
                    for field in ("input_tokens", "output_tokens", "total_tokens")
                ):
                    raise AssertionError("unavailable usage was serialized as zero in CSV")
                _assert_no_sensitive_values(csv_body, sensitive_values, "usage CSV export")

        return AcceptanceResult(
            "new-usage-operator-export",
            "usage 别名/不可用值与单个案脱敏 JSON/CSV",
            PASS,
            "Synthetic HTTP probe passed aliases, null unavailable values, owner-scoped admin access, exact JSON/CSV whitelists, and sensitive-data redaction.",
            scope="new",
        )
    except AssertionError as exc:
        return AcceptanceResult(
            "new-usage-operator-export",
            "usage 别名/不可用值与单个案脱敏 JSON/CSV",
            FAIL,
            _safe_error(exc),
            scope="new",
        )
    except Exception as exc:
        return AcceptanceResult(
            "new-usage-operator-export",
            "usage 别名/不可用值与单个案脱敏 JSON/CSV",
            ERROR,
            _safe_error(exc),
            scope="new",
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
                check_document_service_integration(),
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
    def test_product_run_contract_requires_opaque_run_id_and_hides_paths(self):
        self.assertEqual(
            _require_product_run_id(
                {"status": "success", "run_id": "run-opaque-1", "docx": {"download_url": "/api/runs/run-opaque-1/artifacts/docx"}},
                "run response",
            ),
            "run-opaque-1",
        )
        with self.assertRaisesRegex(AssertionError, "run_id"):
            _require_product_run_id({"run_dir": "C:/private/run-opaque-1"}, "run response")
        with self.assertRaisesRegex(AssertionError, "path"):
            _require_product_run_id(
                {"run_id": "run-opaque-1", "docx": {"output_path": "C:/private/output.docx"}},
                "run response",
            )

    def test_fixture_run_dir_resolves_only_known_run_id_under_run_root(self):
        module = types.SimpleNamespace(RUN_ROOT=Path("C:/synthetic-run-root"))
        self.assertEqual(
            _fixture_run_dir(module, "run-opaque-1"),
            Path("C:/synthetic-run-root/run-opaque-1"),
        )
        with self.assertRaisesRegex(AssertionError, "opaque run_id"):
            _fixture_run_dir(module, "../private")

    def test_workspace_export_contract_requires_service_download_link(self):
        payload = {"status": "success", "run_id": "backup-opaque-1", "download_url": "/files/backup-token"}
        self.assertEqual(_require_workspace_download(payload), "/files/backup-token")
        with self.assertRaisesRegex(AssertionError, "download_url"):
            _require_workspace_download({"status": "success", "output_path": "C:/private/backup.zip"})

    def test_docx_text_reads_split_wordprocessing_runs(self):
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr(
                "word/document.xml",
                """<?xml version="1.0" encoding="UTF-8"?>
                <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                  <w:body><w:p><w:r><w:t>修改后的</w:t></w:r><w:r><w:t>当前文本</w:t></w:r></w:p></w:body>
                </w:document>""",
            )

        self.assertEqual(_docx_text(buffer.getvalue()), "修改后的当前文本")

    def test_docx_block_assertion_checks_text_and_structure(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
          <w:body>
            <w:p><w:pPr><w:pStyle w:val="Heading1"/></w:pPr><w:r><w:t>标题</w:t></w:r></w:p>
            <w:p><w:pPr><w:pStyle w:val="ListParagraph"/></w:pPr><w:r><w:t>• 列表项</w:t></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>表格值</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
          </w:body>
        </w:document>"""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w") as archive:
            archive.writestr("word/document.xml", xml)
        blocks = [
            {"type": "heading", "level": 1, "runs": [{"text": "标题", "marks": []}]},
            {"type": "list", "ordered": False, "items": [[{"text": "列表项", "marks": []}]]},
            {"type": "table", "rows": [[[{"text": "表格值", "marks": []}]]]},
        ]

        self.assertIsNone(_assert_docx_contains_document_blocks(buffer.getvalue(), blocks, "DOCX"))
        without_table_buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "r") as source_archive, zipfile.ZipFile(
            without_table_buffer, "w"
        ) as destination_archive:
            for item in source_archive.infolist():
                payload = source_archive.read(item.filename)
                if item.filename == "word/document.xml":
                    payload = payload.replace(b"<w:tbl>", b"<w:p>").replace(b"</w:tbl>", b"</w:p>")
                destination_archive.writestr(item, payload)
        with self.assertRaisesRegex(AssertionError, "table"):
            _assert_docx_contains_document_blocks(without_table_buffer.getvalue(), blocks, "DOCX")

    def test_usage_whitelist_rejects_diagnostic_fields_and_values(self):
        with self.assertRaisesRegex(AssertionError, "unexpected keys"):
            _require_exact_keys(
                {"run_id": "run-1", "prompt": "sensitive"},
                {"run_id"},
                "usage record",
            )
        with self.assertRaisesRegex(AssertionError, "sensitive value"):
            _assert_no_sensitive_values(
                {"run_id": "run-1", "model": "secret-model"},
                ["secret-model"],
                "usage JSON",
            )

    def test_static_readiness_result_cannot_claim_pass(self):
        with self.assertRaisesRegex(ValueError, "static readiness"):
            AcceptanceResult(
                "frontend",
                "Frontend readiness",
                PASS,
                "markers found",
                evidence_type="static-readiness",
            )

    def test_smart_continuation_readiness_includes_split_module(self):
        with tempfile.TemporaryDirectory() as tmp:
            web_root = Path(tmp)
            (web_root / "app.js").write_text("// host wiring\n", encoding="utf-8")
            (web_root / "index.html").write_text(
                '<script src="completion.js"></script>\n', encoding="utf-8"
            )
            (web_root / "completion.js").write_text(
                "compositionstart compositionend keydown Tab Escape\n", encoding="utf-8"
            )
            with patch.dict(
                check_smart_continuation_integration.__globals__,
                {"WEB_ROOT": web_root},
            ):
                result = check_smart_continuation_integration()

        self.assertEqual(result.status, UNVERIFIED)
        self.assertNotIn("source markers absent", result.evidence)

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
