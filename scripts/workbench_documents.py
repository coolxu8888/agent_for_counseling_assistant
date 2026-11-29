"""Canonical current-document state and safe Word rendering for the Web workbench."""

from __future__ import annotations

import json
import os
import tempfile
import zipfile
import weakref
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock, RLock

from render_docx import render_document_model


DOCUMENT_SCHEMA = "web-workbench-document/v1"
CURRENT_DOCUMENT_FILENAME = "current_document.json"


# These locks serialize CAS operations inside one Python interpreter, which is
# the deployment scope used by the ThreadingHTTPServer host. Multi-process or
# multi-host deployments must provide an external lock or transactional store.
_DOCUMENT_LOCKS_GUARD = Lock()
_DOCUMENT_LOCKS = weakref.WeakValueDictionary()


class DocumentRevisionConflict(RuntimeError):
    """Raised when an expected document revision is no longer current."""

    def __init__(self, current, attempted):
        self.current = deepcopy(current) if current is not None else None
        self.attempted = deepcopy(attempted)
        current_revision = current.get("revision", 0) if current else 0
        super().__init__(f"Document revision conflict: current revision is {current_revision}.")


def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_string(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a non-empty string.")
    return value


def _normalize_marks(value):
    if value is None:
        value = []
    if not isinstance(value, list) or any(mark not in {"bold", "italic"} for mark in value):
        raise ValueError("Inline marks must be a list containing only bold or italic.")
    return sorted(set(value))


def _normalize_runs(value):
    if not isinstance(value, list):
        raise ValueError("runs must be a list.")
    runs = []
    for run in value:
        if not isinstance(run, dict):
            raise ValueError("Each run must be an object.")
        text = run.get("text")
        if not isinstance(text, str):
            raise ValueError("Each run text must be a string.")
        marks = _normalize_marks(run.get("marks", []))
        if runs and runs[-1]["marks"] == marks:
            runs[-1]["text"] += text
        else:
            runs.append({"text": text, "marks": marks})
    return runs


def _normalize_block(block):
    if not isinstance(block, dict):
        raise ValueError("Each document block must be an object.")
    block_type = block.get("type")
    if block_type in {"paragraph", "heading"}:
        normalized = {"type": block_type, "runs": _normalize_runs(block.get("runs", []))}
        if block_type == "heading":
            level = block.get("level")
            if isinstance(level, bool) or not isinstance(level, int) or level not in {1, 2, 3}:
                raise ValueError("Heading level must be 1, 2, or 3.")
            normalized["level"] = level
        return normalized
    if block_type == "list":
        if not isinstance(block.get("ordered"), bool):
            raise ValueError("List ordered must be a boolean.")
        items = block.get("items")
        if not isinstance(items, list):
            raise ValueError("List items must be a list.")
        return {
            "type": "list",
            "ordered": block["ordered"],
            "items": [_normalize_runs(item) for item in items],
        }
    if block_type == "table":
        rows = block.get("rows")
        if not isinstance(rows, list):
            raise ValueError("Table rows must be a list.")
        normalized_rows = []
        for row in rows:
            if not isinstance(row, list):
                raise ValueError("Each table row must be a list.")
            normalized_rows.append([_normalize_runs(cell) for cell in row])
        return {"type": "table", "rows": normalized_rows}
    raise ValueError(f"Unsupported document block type: {block_type!r}.")


def normalize_document(document):
    """Validate and return a deterministic copy of a canonical document."""

    if not isinstance(document, dict):
        raise ValueError("Document must be a JSON object.")
    schema = document.get("schema")
    if schema != DOCUMENT_SCHEMA:
        raise ValueError(f"Document schema must be {DOCUMENT_SCHEMA!r}.")
    document_id = _require_string(document.get("document_id"), "document_id")
    revision = document.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 0:
        raise ValueError("revision must be a non-negative integer.")
    updated_at = _require_string(document.get("updated_at"), "updated_at")
    try:
        datetime.fromisoformat(updated_at.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError("updated_at must be an ISO 8601 timestamp.") from exc
    template_ref = document.get("template_ref")
    if template_ref is not None and not isinstance(template_ref, str):
        raise ValueError("template_ref must be a string or null.")
    blocks = document.get("blocks")
    if not isinstance(blocks, list):
        raise ValueError("blocks must be a list.")
    return {
        "schema": DOCUMENT_SCHEMA,
        "document_id": document_id,
        "revision": revision,
        "updated_at": updated_at,
        "template_ref": template_ref,
        "blocks": [_normalize_block(block) for block in blocks],
    }


def new_document(document_id, blocks, *, template_ref=None, revision=0, updated_at=None):
    return normalize_document(
        {
            "schema": DOCUMENT_SCHEMA,
            "document_id": document_id,
            "revision": revision,
            "updated_at": updated_at or _now_iso(),
            "template_ref": template_ref,
            "blocks": blocks,
        }
    )


def _document_path(run_dir):
    return Path(run_dir) / CURRENT_DOCUMENT_FILENAME


def _document_lock(run_dir):
    key = os.path.normcase(str(_document_path(run_dir).resolve(strict=False)))
    with _DOCUMENT_LOCKS_GUARD:
        lock = _DOCUMENT_LOCKS.get(key)
        if lock is None:
            lock = RLock()
            _DOCUMENT_LOCKS[key] = lock
        return lock


def _atomic_write_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(value, stream, ensure_ascii=False, indent=2, sort_keys=True)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def load_current_document(run_dir):
    path = _document_path(run_dir)
    if not path.exists():
        return None
    return normalize_document(json.loads(path.read_text(encoding="utf-8")))


def save_current_document(run_dir, document, *, expected_revision=None):
    candidate = normalize_document(document)
    with _document_lock(run_dir):
        current = load_current_document(run_dir)
        current_revision = current["revision"] if current else 0
        if expected_revision is not None and expected_revision != current_revision:
            raise DocumentRevisionConflict(current, candidate)
        if current and current["document_id"] != candidate["document_id"]:
            raise ValueError("document_id cannot change for an existing run.")
        candidate["revision"] = current_revision + 1
        candidate["updated_at"] = _now_iso()
        candidate = normalize_document(candidate)
        _atomic_write_json(_document_path(run_dir), candidate)
        return candidate


def _failure(revision, message):
    return {
        "status": "FAIL",
        "revision": revision,
        "issues": [{"level": "ERROR", "message": str(message)}],
    }


def _intake_export_document(run_dir, document):
    """Hide exact legacy W1 metadata groups in a rendering copy only."""
    try:
        source = json.loads((Path(run_dir) / "structured_output.json").read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        return document
    if (not isinstance(source, dict) or source.get("workflow") != "W1"
            or source.get("document_type") != "intake_form"):
        return document

    def plain_text(block):
        runs = block.get("runs", [])
        if len(runs) == 1 and not runs[0].get("marks"):
            return runs[0].get("text")
        return None

    def metadata_group(blocks):
        if len(blocks) != 6:
            return False
        level = blocks[0].get("level")
        for index, label in enumerate(("必填", "敏感信息", "风险相关")):
            heading, value = blocks[index * 2:index * 2 + 2]
            if (heading.get("type") != "heading" or heading.get("level") != level
                    or plain_text(heading) != label or value.get("type") != "paragraph"
                    or plain_text(value) not in {"是", "否"}):
                return False
        return True

    exported = deepcopy(document)
    blocks = exported["blocks"]
    filtered = []
    index = 0
    while index < len(blocks):
        if metadata_group(blocks[index:index + 6]):
            index += 6
        else:
            filtered.append(blocks[index])
            index += 1
    exported["blocks"] = filtered
    return exported


def render_current_document(run_dir, *, output_path=None, template_path=None):
    run_dir = Path(run_dir)
    document = load_current_document(run_dir)
    revision = document["revision"] if document else 0
    if document is None:
        return _failure(revision, "Current document does not exist.")
    destination = Path(output_path) if output_path else run_dir / "output.docx"
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{destination.name}.", suffix=".tmp.docx", dir=destination.parent)
    os.close(fd)
    try:
        result = render_document_model(
            _intake_export_document(run_dir, document), temporary, template_path=template_path
        )
        if result.get("status") != "PASS":
            return _failure(revision, result.get("issues") or "DOCX rendering failed.")
        os.replace(temporary, destination)
        response = {
            "status": "PASS",
            "revision": revision,
            "output_file": str(destination),
        }
        if template_path is not None:
            response["template_file"] = str(template_path)
        return response
    except Exception as exc:
        return _failure(revision, exc)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def delete_current_document(run_dir):
    with _document_lock(run_dir):
        path = _document_path(run_dir)
        try:
            path.unlink()
        except FileNotFoundError:
            return
