import argparse
import base64
import csv
import hashlib
import io
import json
import mimetypes
import os
import re
import shutil
import sys
import tempfile
import threading
import time
import zipfile
from functools import wraps
from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse


SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from run_agent import (
    AgentInputError,
    AgentRunResult,
    create_run_dir,
    detect_w1_mode,
    normalize_usage,
    run_agent_once,
    run_continuation,
)
from model_attribution import configured_model_attribution, run_model_attribution
from fill_docx_template import (
    extract_template_slots,
    fill_docx_template,
    fill_docx_template_from_raw,
    fill_docx_template_with_llm_mapping,
    is_placeholder_text,
)
from render_docx import render_docx
from workbench_store import WorkbenchStore, parse_iso, utc_now
from workbench_ocr import OcrError, OcrService, MAX_BODY_BYTES
from workbench_document_parser import DocumentError, MAX_DOCUMENT_BODY_BYTES
from workbench_document_import import DocumentImportService


ROOT = Path(__file__).resolve().parents[1]
WEB_ROOT = ROOT / "web-workbench"
RUN_ROOT = ROOT / "agent-runs"
DATA_ROOT = ROOT / "workbench-data"
UPLOAD_ROOT = DATA_ROOT / "uploads"
DOCS_ROOT = ROOT / "docs"
DB_PATH = DATA_ROOT / "workbench.sqlite3"
ICON_PATH = ROOT / "Gemini_Generated_Image_agent\u56fe\u6807.png"
RUN_LOG_PATH = ROOT / "workbench-run-log.jsonl"
SESSION_COOKIE = "workbench_session"
MOBILE_API_VERSION = "v1"
MOBILE_API_PREFIX = f"/api/mobile/{MOBILE_API_VERSION}"
STORE = WorkbenchStore(DB_PATH, UPLOAD_ROOT)
OCR_SERVICE = OcrService()
DOCUMENT_IMPORT_SERVICE = DocumentImportService(OCR_SERVICE)
_DOCUMENT_MODULE = None
_DOCUMENT_RUN_LOCKS = {}
_DOCUMENT_RUN_LOCKS_GUARD = threading.Lock()
_CONTINUATION_LAST_REQUEST = {}
_CONTINUATION_LOCK = threading.Lock()
WORKSPACE_BACKUP_VERSION = 1
CURRENT_DOCUMENT_FILENAME = "current_document.json"
WORKSPACE_BACKUP_MAX_BASE64_BYTES = 32 * 1024 * 1024
WORKSPACE_BACKUP_MAX_COMPRESSED_BYTES = 24 * 1024 * 1024
WORKSPACE_BACKUP_MAX_ENTRIES = 2000
WORKSPACE_BACKUP_MAX_ENTRY_BYTES = 16 * 1024 * 1024
WORKSPACE_BACKUP_MAX_TOTAL_BYTES = 64 * 1024 * 1024
WORKSPACE_BACKUP_MAX_SIGNED_SIZE = (1 << 63) - 1
RUN_ARTIFACT_FILE_NAMES = {
    "input": "input.json",
    "prompt_package": "prompt_package.txt",
    "metadata": "metadata.json",
    "raw_output": "raw_output.txt",
    "clean_output": "clean_output.md",
    "structured_output": "structured_output.json",
    "structured_check": "structured_check.json",
    "safety_check": "safety_check.json",
    "docx": "output.docx",
    "docx_check": "docx_check.json",
    "filled_template": "filled_template.docx",
    "template_draft": "template_draft.json",
    "template_report": "template_fill_report.json",
}


def get_document_module():
    """Load B's canonical document service lazily so C remains independently testable."""
    global _DOCUMENT_MODULE
    if _DOCUMENT_MODULE is not None:
        return _DOCUMENT_MODULE
    try:
        import workbench_documents
    except ImportError:
        return None
    _DOCUMENT_MODULE = workbench_documents
    return _DOCUMENT_MODULE


@contextmanager
def locked_document_run(run_dir):
    key = str(Path(run_dir).resolve())
    with _DOCUMENT_RUN_LOCKS_GUARD:
        lock = _DOCUMENT_RUN_LOCKS.setdefault(key, threading.RLock())
    with lock:
        yield


@contextmanager
def locked_document_runs(run_records):
    run_dirs = sorted(
        {
            str(Path(str(record.get("run_dir") or "")).resolve())
            for record in (run_records or [])
            if record.get("run_dir")
        }
    )
    with ExitStack() as stack:
        for run_dir in run_dirs:
            stack.enter_context(locked_document_run(run_dir))
        yield

DEMO_SCENARIOS = [
    {
        "id": "case-family-boundary",
        "title": "Recommended demo: W2 case background",
        "workflow": "W2",
        "summary": "A de-identified biopsychosocial case background request focused on family pressure, protective factors, and uncertainty. This is the strongest end-to-end sample for first-pass validation.",
        "input": (
            "Please organize this de-identified biopsychosocial case background. The client is a 24-year-old recent hire who has had"
            " insomnia for about six months due to family pressure about marriage and anxiety about job performance."
            " After an argument with her father last week, she drank heavily alone but denied self-harm thoughts."
            " She has completed two outside counseling sessions. Current concerns include mood swings, lower"
            " concentration, and avoiding communication with family. Separate presenting concerns, known facts, working hypotheses,"
            " missing information, protective factors, and risk follow-up questions."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "intake_sleep-stress",
        "title": "W1 Demo: Intake guide",
        "workflow": "W1",
        "summary": "A de-identified intake request with sleep issues, family stress, and a mild risk prompt.",
        "input": (
            "Create an intake information guide for a de-identified university student. Over the last two weeks,"
            " graduate-school pressure has worsened her sleep, and conflict with a roommate has increased stress."
            " She has occasionally said she wants to disappear for a while, but she reports no plan and is still"
            " willing to attend classes. Prepare first-session questions and clearly flag the risk and protective"
            " factors that need follow-up."
        ),
        "output_style": "professional_concise",
    },
    {
        "id": "initial-interview-material-to-bps-background",
        "title": "W2 Demo: Intake material to BPS background",
        "workflow": "W2",
        "summary": "A boundary case where completed first-interview material should be reorganized into a supervision-oriented BPS background rather than kept in the fixed W1 summary template.",
        "input": (
            "These are completed first interview notes. Organize them into a BPS case background for supervision,"
            " keep known facts, working hypotheses, protective factors, and risk follow-up questions visible,"
            " and do not keep the fixed initial interview summary template."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "chinese-intake-material-to-bps-background",
        "title": "W2 Demo: Chinese intake material to BPS background",
        "workflow": "W2",
        "summary": "A Chinese-heavy boundary case where first-interview material should be rewritten into a supervision-oriented BPS case background instead of staying in the fixed W1 summary template.",
        "input": (
            "把这份首访材料改写成督导讨论用的个案背景，按BPS整理已知事实、信息缺口、保护因素和风险追问，"
            "而不是固定初访总结模板。"
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "loose-intake-summary-negation-to-bps-background",
        "title": "W2 Demo: Loose intake-summary negation",
        "workflow": "W2",
        "summary": "A looser W1-vs-W2 boundary where completed intake notes should become a supervision BPS background instead of staying in the usual initial interview summary format.",
        "input": (
            "Use these completed intake notes to build a supervision case background with BPS, known facts,"
            " protective factors, and risk follow-up questions. Do not keep it as the usual initial interview summary."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "chinese-loose-intake-summary-negation-to-bps-background",
        "title": "W2 Demo: Chinese loose intake-summary negation",
        "workflow": "W2",
        "summary": "A Chinese-heavy loose-negation boundary where completed intake material should become a supervision BPS background instead of staying in the usual initial interview summary.",
        "input": (
            "请把这份已完成的首访材料整理成督导讨论用的个案背景，按BPS梳理已知事实、信息缺口、保护因素和风险追问，"
            "不要还是按常规初访总结。"
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "regular-intake-summary-negation-to-bps-background",
        "title": "W2 Demo: Regular intake-summary negation",
        "workflow": "W2",
        "summary": "A supervision boundary where completed intake materials should become a BPS case background instead of staying in the regular initial interview summary, while preserving confidentiality and risk follow-up cues.",
        "input": (
            "Please organize these completed intake materials into a BPS supervision case background with confidentiality limits,"
            " risk follow-up questions, and protective factors; this is for case discussion, not the regular initial interview summary."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "standard-risk-block-negation-to-bps-background",
        "title": "W2 Demo: Standard risk-block negation",
        "workflow": "W2",
        "summary": "A mixed-risk boundary where completed first-interview material should become a supervision BPS background instead of staying in the standard intake-summary risk block.",
        "input": (
            "Use completed first interview material to write a supervision case background with protective factors"
            " and risk follow-up questions, not the standard initial interview summary risk block."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "bilingual-risk-block-negation-to-bps-background",
        "title": "W2 Demo: Bilingual risk-block negation",
        "workflow": "W2",
        "summary": "A bilingual mixed-risk boundary where completed first-interview material should become a supervision case background instead of going back into the standard intake-summary risk block.",
        "input": (
            "请把已完成的首访材料整理成督导 case background，保留 protective factors 和 risk follow-up questions，"
            "不要把它放回 standard initial interview summary risk block。"
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "session-sleep-communication",
        "title": "W3 Demo: Session note",
        "workflow": "W3",
        "summary": "A de-identified session note request with clear theme, intervention focus, and risk boundary.",
        "input": (
            "Draft a de-identified session note. The client reports difficulty falling asleep over the last week"
            " and felt hurt after a conversation with her mother. She denies self-harm or suicide plans. This"
            " session focused on emotion labeling and preparing for the next difficult conversation. Generate the"
            " counseling record and preserve any details that still need follow-up."
        ),
        "output_style": "institutional_record",
    },
    {
        "id": "session-dap-risk-change",
        "title": "W3 Demo: DAP risk update",
        "workflow": "W3",
        "summary": "A de-identified DAP record request that emphasizes bounded risk-change documentation and counselor follow-up actions.",
        "input": (
            "Write a DAP counseling record from this de-identified session note. The client said her panic dropped from last week,"
            " but she still fears making mistakes in tomorrow's work presentation. She denied current suicide plan or intent,"
            " but last week she said she sometimes wished she could disappear. Today the counselor reviewed the change in risk,"
            " confirmed she would contact a friend tonight, and asked her to return if suicidal thoughts increase. Keep the risk-change"
            " documentation explicit and bounded."
        ),
        "output_style": "institutional_record",
    },
    {
        "id": "session-birp-risk-change",
        "title": "W3 Demo: BIRP record",
        "workflow": "W3",
        "summary": "A de-identified BIRP record request with mixed-language note fragments, confidentiality boundary reminders, and explicit risk-change follow-up.",
        "input": (
            "Write a BIRP counseling record from today's de-identified session note. The client described crying after a roommate conflict,"
            " sleep worse for three nights, and said 'sometimes I just want to disappear for a bit,' but denied a current suicide plan or intent."
            " 咨询师回顾了保密边界，示范了 grounding steps，并确认如果今晚情绪明显升级，她会联系一位朋友。"
            " Keep the BIRP structure clear, document the risk change cautiously, and preserve counselor-facing follow-up actions only."
        ),
        "output_style": "institutional_record",
    },
    {
        "id": "conceptualization-criticism-cycle",
        "title": "W4 Demo: CBT conceptualization",
        "workflow": "W4",
        "summary": "A de-identified conceptualization request that asks for a framework-specific hypothesis without turning into diagnosis or treatment planning.",
        "input": (
            "Build a CBT case conceptualization for this de-identified case. The client is a 26-year-old teacher"
            " who becomes intensely anxious before performance reviews, replays criticism for days, and then avoids"
            " replying to colleagues. She grew up with frequent comparisons to higher-performing cousins. After a"
            " recent conflict with her supervisor, she reported poor sleep and thoughts such as 'If I make one mistake,"
            " everyone will see I am inadequate.' She denied suicide plans. Separate known facts, working hypotheses,"
            " risk considerations, and questions that still need verification."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "conceptualization-bilingual-session-note-boundary",
        "title": "W4 Demo: Bilingual session-note to conceptualization",
        "workflow": "W4",
        "summary": "A bilingual boundary case where today's session note is only source material for a CBT conceptualization rather than a counseling record.",
        "input": (
            "请根据今天session note整理CBT概念化，保留working hypotheses，不要写成咨询记录。"
            " Separate known facts, working hypotheses, risk considerations, and questions that still need verification."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "next-session-criticism-cycle",
        "title": "W5 Demo: Next-session plan",
        "workflow": "W5",
        "summary": "A de-identified single-session planning request that stays framework-aware without turning into a full treatment roadmap.",
        "input": (
            "Create a CBT next-session plan for this de-identified case. The client is a 26-year-old teacher"
            " who becomes intensely anxious before performance reviews, replays criticism for days, and avoids"
            " replying to colleagues after conflicts. Last session clarified a likely criticism-anxiety-avoidance"
            " cycle, and she denied suicide plans. Generate one bounded plan for the next counseling session only,"
            " including the session goal, focus areas, suggested questions, risk check points, and any optional"
            " between-session task that would still need counselor judgment."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "next-session-chinese-session-note-source-material",
        "title": "W5 Demo: Chinese session-note to next-session plan",
        "workflow": "W5",
        "summary": "A Chinese-heavy source-material planning request that keeps today's session record cues inside one bounded next-session plan instead of drifting into counseling-record formatting.",
        "input": (
            "请用今天的会谈记录作为素材，整理下一次咨询计划，保留风险检查点，"
            "不要写成咨询记录，只聚焦下一次会谈。"
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "roadmap-criticism-cycle",
        "title": "W6 Demo: Counseling roadmap",
        "workflow": "W6",
        "summary": "A bounded multi-session roadmap request that stays framework-aware without turning into a rigid treatment prescription.",
        "input": (
            "Create an integrative counseling roadmap for this de-identified case. The client is a 26-year-old teacher"
            " who becomes intensely anxious before performance reviews, replays criticism for days, and avoids replying"
            " to colleagues after conflicts. Earlier work identified a likely criticism-anxiety-avoidance cycle, poor"
            " sleep after supervisor conflicts, and no reported suicide plan. Build a bounded roadmap with phases,"
            " hypotheses to verify, session focus options, risk monitoring checkpoints, collaboration or referral"
            " reminders, and explicit do-not-do boundaries."
        ),
        "output_style": "supervision_summary",
    },
    {
        "id": "roadmap-bilingual-session-note-source-material",
        "title": "W6 Demo: Bilingual session-note to roadmap",
        "workflow": "W6",
        "summary": "A bilingual boundary case where today's session note is only source material for a phased multi-session roadmap rather than a counseling record.",
        "input": (
            "请把今天的session note作为素材，整理接下来几次咨询的路线图，"
            "包含 immediate next session 和 later phases，保留风险检查点，不要写成咨询记录。"
        ),
        "output_style": "supervision_summary",
    },
]

AGENT_STYLE_INSTRUCTIONS = {
    "default": "",
    "professional_concise": (
        "\u8bf7\u4f7f\u7528\u4e13\u4e1a\u3001\u7b80\u6d01\u3001\u6e05\u6670\u7684\u54a8\u8be2\u8bb0\u5f55\u8bed\u8a00\u8f93\u51fa\u3002"
        " Use professional, concise, clear counseling documentation language."
        " Match the user's language unless they ask for a different one."
    ),
    "warm_clinical": (
        "\u8bf7\u4f7f\u7528\u6e29\u548c\u3001\u652f\u6301\u6027\u3001\u4f46\u4ecd\u4fdd\u6301\u4e13\u4e1a\u8fb9\u754c\u7684\u4e34\u5e8a\u8bed\u8a00\u8f93\u51fa\u3002"
        " Use warm, supportive clinical language while maintaining professional boundaries."
        " Match the user's language unless they ask for a different one."
    ),
    "institutional_record": (
        "\u8bf7\u4f7f\u7528\u6b63\u5f0f\u3001\u514b\u5236\u3001\u9002\u5408\u673a\u6784\u7559\u6863\u7684\u8bb0\u5f55\u8bed\u8a00\u8f93\u51fa\u3002"
        " Use formal, restrained language suitable for institutional documentation."
        " Match the user's language unless they ask for a different one."
    ),
    "supervision_summary": (
        "\u8bf7\u4f7f\u7528\u9002\u5408\u7763\u5bfc\u8ba8\u8bba\u7684\u8bed\u8a00\u8f93\u51fa\uff0c\u7a81\u51fa\u4e8b\u5b9e\u3001\u5047\u8bbe\u3001\u98ce\u9669\u8fb9\u754c\u548c\u540e\u7eed\u5de5\u4f5c\u91cd\u70b9\u3002"
        " Write for supervision review, highlighting facts, hypotheses, risk boundaries, and next steps."
        " Match the user's language unless they ask for a different one."
    ),
    "custom": "",
}

WORKFLOW_LABELS = {
    "AUTO": "Auto detect",
    "W1": "Initial interview",
    "W2": "Case background (BPS)",
    "W3": "Session note",
    "W4": "Conceptualization",
    "W5": "Next-session plan",
    "W6": "Counseling roadmap",
}

ROUTING_RULES = {
    "W1": {
        "positive": [
            (r"before (the )?first (interview|session)", 5),
            (r"first interview notes", 5),
            (r"intake question guide", 5),
            (r"intake guide", 4),
            (r"intake checklist", 4),
            (r"intake form", 4),
            (r"information collection", 4),
            (r"information gathering", 3),
            (r"what (i|we) still need to ask", 5),
            (r"still need to ask", 4),
            (r"initial interview summary", 5),
            (r"first interview summary", 5),
            (r"summarize (these|this)? ?(initial|first) interview notes", 6),
            (r"organize (these|this)? ?(initial|first) interview notes", 5),
            (r"fixed intake template", 5),
            (r"initial interview template", 5),
            (r"initial interview", 3),
            (r"\bintake\b", 2),
            (r"\u521d\u8bbf", 4),
            (r"\u9996\u8bbf", 4),
            (r"\u521d\u59cb\u8bbf\u8c08", 4),
            (r"\u9996\u6b21\u8bbf\u8c08", 4),
            (r"\u4fe1\u606f\u6536\u96c6", 4),
            (r"\u8bbf\u8c08\u8868", 3),
            (r"\u6536\u96c6\u8868", 3),
            (r"\u6765\u8bbf\u4fe1\u606f", 3),
            (r"\u521d\u8bbf\u603b\u7ed3", 6),
            (r"\u521d\u8bbf\u7b14\u8bb0", 5),
            (r"\u5df2\u5b8c\u6210\u7684?\u521d\u8bbf\u8bb0\u5f55", 5),
            (r"\u5df2\u5b8c\u6210\u7684?\u9996\u8bbf\u6750\u6599", 5),
            (r"\u9996\u8bbf\u539f\u59cb\u8bb0\u5f55", 6),
            (r"\u9996\u6b21\u8bbf\u8c08\u539f\u59cb\u8bb0\u5f55", 6),
            (r"\u9996\u8bbf\u6750\u6599", 5),
            (r"\u9996\u6b21\u8bbf\u8c08\u6750\u6599", 5),
            (r"\u7b2c\u4e00\u6b21\u8bbf\u8c08\u6750\u6599", 5),
            (r"\u521d\u59cb\u8bbf\u8c08\u6750\u6599\u603b\u7ed3", 6),
            (r"\u521d\u59cb\u8bbf\u8c08\u6a21\u677f", 5),
            (r"\u56fa\u5b9a\u521d\u8bbf\u6a21\u677f", 5),
            (r"\u56fa\u5b9a\u521d\u8bbf\u603b\u7ed3\u6a21\u677f", 5),
            (r"\u56fa\u5b9a\u6a21\u677f\u603b\u7ed3", 5),
            (r"\u56fa\u5b9a\u6a21\u677f.*(?:\u6574\u7406|\u68b3\u7406|\u5f52\u6863)", 5),
        ],
        "negative": [
            (r"session note|progress note|counseling record|session record|soap|dap|birp", 4),
            (r"notes from today|risk update|next session focus", 3),
            (r"roadmap|multi-session|multi session|phases?", 4),
        ],
    },
    "W2": {
        "positive": [
            (r"case summary", 5),
            (r"organi[sz]e the case", 5),
            (r"case background", 4),
            (r"biopsychosocial", 4),
            (r"\bbps\b", 4),
            (r"supervision summary", 4),
            (r"protective factors?", 4),
            (r"follow-up questions?", 3),
            (r"case background organization", 5),
            (r"diagnosis questions", 4),
            (r"risk signals", 4),
            (r"missing facts", 4),
            (r"information gaps?", 4),
            (r"de-identified case", 3),
            (r"\u4e2a\u6848\u4fe1\u606f", 4),
            (r"\u4e2a\u6848\u80cc\u666f", 4),
            (r"\u7763\u5bfc", 3),
            (r"\u7763\u5bfc\u8ba8\u8bba", 3),
            (r"\u53bb\u8bc6\u522b", 3),
            (r"\u8bca\u65ad", 4),
            (r"\u98ce\u9669\u4fe1\u53f7", 4),
            (r"\u4fdd\u62a4\u56e0\u7d20", 4),
            (r"\u540e\u7eed\u8ffd\u95ee", 3),
            (r"\u4fe1\u606f\u7f3a\u53e3", 4),
        ],
        "negative": [
            (r"next-session plan|next session plan|session agenda", 4),
            (r"roadmap|multi-session|multi session|phases?", 4),
        ],
    },
    "W3": {
        "positive": [
            (r"session note", 5),
            (r"progress note", 5),
            (r"counseling note", 5),
            (r"counselling note", 5),
            (r"counseling record", 5),
            (r"session record", 5),
            (r"risk update", 4),
            (r"next session focus", 4),
            (r"notes from today", 4),
            (r"\bsoap\b|\bdap\b|\bbirp\b", 5),
            (r"\u54a8\u8be2\u8bb0\u5f55", 5),
            (r"\u98ce\u9669\u53d8\u5316", 4),
            (r"\u603b\u7ed3", 2),
            (r"\u5e72\u9884", 3),
        ],
        "negative": [
            (r"before (the )?first (interview|session)", 4),
            (r"intake guide|intake checklist", 4),
            (r"initial interview summary|fixed intake template", 4),
            (r"\u521d\u8bbf\u603b\u7ed3|\u56fa\u5b9a\u521d\u8bbf\u6a21\u677f", 4),
            (r"roadmap|multi-session|multi session|phases?", 4),
        ],
    },
    "W4": {
        "positive": [
            (r"case formulation", 5),
            (r"case conceptualization", 5),
            (r"conceptualize this case", 5),
            (r"conceptualization hypothesis", 4),
            (r"working hypotheses?", 4),
            (r"\bcbt\b", 3),
            (r"psychodynamic", 3),
            (r"humanistic", 3),
            (r"integrative", 3),
            (r"\bframework\b", 3),
            (r"\u4e2a\u6848\u6982\u5ff5\u5316|个案概念化", 5),
            (r"\u6982\u5ff5\u5316|概念化", 4),
            (r"\u8ba4\u77e5\u884c\u4e3a|认知行为", 3),
            (r"\u4eba\u672c|人本", 3),
            (r"\u7cbe\u795e\u52a8\u529b|精神动力", 3),
            (r"\u6574\u5408\u53d6\u5411|整合取向", 3),
            (r"\u6d41\u6d3e|流派", 3),
        ],
        "negative": [
            (r"next-session plan|next session plan|session agenda", 3),
            (r"roadmap|multi-session|multi session|phases?", 4),
        ],
    },
    "W5": {
        "positive": [
            (r"next-session plan", 5),
            (r"next session plan", 5),
            (r"plan (only )?the next (counseling )?session", 5),
            (r"only (do|plan) (the )?next session", 5),
            (r"just (do|plan) the next session", 5),
            (r"rather than (a )?(session note|progress note|counseling record).*(next session|session agenda)", 6),
            (r"instead of (a )?(session note|progress note|counseling record).*(next session|session agenda)", 6),
            (r"session agenda", 4),
            (r"upcoming session", 4),
            (r"focus for the next session", 4),
            (r"immediate next session", 4),
            (r"risk check points", 3),
            (r"\u4e0b\u6b21\u54a8\u8be2\u8ba1\u5212", 5),
            (r"\u4e0b\u6b21\u4f1a\u8c08\u8ba1\u5212", 5),
            (r"\u4e0b\u4e00\u6b21\u54a8\u8be2", 4),
            (r"\u53ea\u89c4\u5212.*next session", 6),
            (r"\u53ea\u505a.*\u4e0b\u6b21\u54a8\u8be2", 6),
            (r"\u53ea\u505a.*\u4e0b\u4e00\u6b21\u54a8\u8be2", 6),
            (r"\u53ea\u9700.*\u4e0b\u6b21\u54a8\u8be2", 5),
            (r"\u800c\u4e0d\u662f.*(?:session note|progress note|counseling record|\u54a8\u8be2\u8bb0\u5f55).*\u4e0b\u6b21\u54a8\u8be2", 6),
            (r"next session.*\u4e0d\u8981.*roadmap", 6),
            (r"\u4f1a\u8c08\u8bae\u7a0b", 4),
            (r"\u4e0b\u6b65\u5de5\u4f5c\u91cd\u70b9", 4),
        ],
        "negative": [
            (r"roadmap|multi-session|multi session|phased roadmap|phase plan|next several sessions|later phases", 6),
        ],
    },
    "W6": {
        "positive": [
            (r"counseling roadmap", 5),
            (r"multi-session", 5),
            (r"multi session", 5),
            (r"phased roadmap", 5),
            (r"phase plan", 4),
            (r"next several sessions", 5),
            (r"later phases", 4),
            (r"next several counseling sessions", 6),
            (r"use .*session note.*source material.*roadmap", 6),
            (r"\broadmap\b", 3),
            (r"\u54a8\u8be2\u8def\u7ebf\u56fe", 5),
            (r"\u591a\u8282\u54a8\u8be2", 5),
            (r"\u591a\u9636\u6bb5", 4),
            (r"\u5206\u9636\u6bb5", 4),
            (r"\u8def\u7ebf\u56fe", 4),
            (r"\u63a5\u4e0b\u6765\u51e0\u6b21\u54a8\u8be2", 6),
            (r"\u4ee5.*session note.*\u4f5c\u4e3a\u7d20\u6750.*\u8def\u7ebf\u56fe", 6),
        ],
        "negative": [
            (r"plan (only )?the next (counseling )?session", 3),
            (r"\u53ea\u89c4\u5212.*next session", 6),
            (r"\u4e0d\u8981.*roadmap", 5),
            (r"not a roadmap|don't do a roadmap|do not do a roadmap", 5),
        ],
    },
}


NEGATED_RECORD_FORMAT_PATTERNS = [
    r"not a session note",
    r"not the session note",
    r"not a counseling record",
    r"not a session record",
    r"not a progress note",
    r"not a soap note",
    r"not a dap note",
    r"don't write.*session note",
    r"do not write.*session note",
    r"don't write.*counseling record",
    r"do not write.*counseling record",
    r"don't write.*soap",
    r"do not write.*soap",
    r"don't write.*dap",
    r"do not write.*dap",
    r"don't write.*birp",
    r"do not write.*birp",
    r"不要写成.*session note",
    r"不要写成.*counseling record",
    r"不要写成.*咨询记录",
    r"不要写成.*birp",
    r"不是.*session note",
    r"不是.*counseling record",
    r"不是.*birp",
]


EXTRA_NEGATED_RECORD_FORMAT_PATTERNS = [
    r"not asking for (a )?(session note|progress note|counseling record)",
    r"rather than (a )?(session note|progress note|counseling record)",
    r"instead of (a )?(session note|progress note|counseling record)",
    r"don't need (a )?(session note|progress note|counseling record)",
    r"do not need (a )?(session note|progress note|counseling record)",
    r"not asking for (a )?(soap|dap|birp)",
    r"rather than (a )?(soap|dap|birp)",
    r"instead of (a )?(soap|dap|birp)",
    r"don't need (a )?(soap|dap|birp)",
    r"do not need (a )?(soap|dap|birp)",
    r"\u4e0d\u8981\u5199\u6210.*session note",
    r"\u4e0d\u8981\u5199\u6210.*progress note",
    r"\u4e0d\u8981\u5199\u6210.*counseling record",
    r"\u4e0d\u8981\u5199\u6210.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u4e0d\u8981\u5199\u6210.*soap",
    r"\u4e0d\u8981\u5199\u6210.*dap",
    r"\u4e0d\u8981\u5199\u6210.*birp",
    r"\u4e0d\u662f.*session note",
    r"\u4e0d\u662f.*progress note",
    r"\u4e0d\u662f.*counseling record",
    r"\u4e0d\u662f.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u4e0d\u662f.*soap",
    r"\u4e0d\u662f.*dap",
    r"\u4e0d\u662f.*birp",
    r"\u4e0d\u662f\u8981.*session note",
    r"\u4e0d\u662f\u8981.*progress note",
    r"\u4e0d\u662f\u8981.*counseling record",
    r"\u4e0d\u662f\u8981.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u4e0d\u662f\u8981.*soap",
    r"\u4e0d\u662f\u8981.*dap",
    r"\u4e0d\u662f\u8981.*birp",
    r"\u4e0d\u7528.*session note",
    r"\u4e0d\u7528.*progress note",
    r"\u4e0d\u7528.*counseling record",
    r"\u4e0d\u7528.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u4e0d\u7528.*soap",
    r"\u4e0d\u7528.*dap",
    r"\u4e0d\u7528.*birp",
    r"\u5148\u4e0d\u505a.*session note",
    r"\u5148\u4e0d\u505a.*progress note",
    r"\u5148\u4e0d\u505a.*counseling record",
    r"\u5148\u4e0d\u505a.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u5148\u4e0d\u8981\u505a.*session note",
    r"\u5148\u4e0d\u8981\u505a.*progress note",
    r"\u5148\u4e0d\u8981\u505a.*counseling record",
    r"\u5148\u4e0d\u8981\u505a.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u5148\u4e0d\u505a.*soap",
    r"\u5148\u4e0d\u505a.*dap",
    r"\u5148\u4e0d\u505a.*birp",
    r"\u5148\u4e0d\u8981\u505a.*soap",
    r"\u5148\u4e0d\u8981\u505a.*dap",
    r"\u5148\u4e0d\u8981\u505a.*birp",
    r"\u800c\u4e0d\u662f.*session note",
    r"\u800c\u4e0d\u662f.*progress note",
    r"\u800c\u4e0d\u662f.*counseling record",
    r"\u800c\u4e0d\u662f.*\u54a8\u8be2\u8bb0\u5f55",
    r"\u800c\u4e0d\u662f.*soap",
    r"\u800c\u4e0d\u662f.*dap",
    r"\u800c\u4e0d\u662f.*birp",
    r"不要写成.*咨询记录",
    r"不要写成.*session note",
    r"不是.*咨询记录",
    r"不是.*session note",
]


def workflow_label(workflow):
    return WORKFLOW_LABELS.get(str(workflow or "").upper(), str(workflow or ""))


def describe_workflow_mode(payload):
    workflow = str(payload.get("detected_workflow") or payload.get("workflow") or "").upper()
    if workflow != "W1":
        return None

    w1_mode = (
        payload.get("w1_mode")
        or ((payload.get("metadata") or {}).get("w1_mode") if isinstance(payload.get("metadata"), dict) else None)
    )
    structured_output = payload.get("structured_output") if isinstance(payload.get("structured_output"), dict) else {}
    known_clues = structured_output.get("known_clues") if isinstance(structured_output, dict) else None
    if not isinstance(known_clues, list):
        known_clues = []
    clue_summaries = []
    for clue in known_clues:
        if isinstance(clue, str):
            text = clue.strip()
        elif isinstance(clue, dict):
            content = clue.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            text = content.strip()
            source = clue.get("source")
            if isinstance(source, str) and source.strip():
                text += " (source: " + source.strip() + ")"
        else:
            continue
        if text:
            clue_summaries.append(text)
        if len(clue_summaries) == 3:
            break

    if w1_mode == "initial_interview_summary":
        return {
            "workflow_mode": w1_mode,
            "workflow_mode_label": "Initial interview summary",
            "workflow_mode_notice": "Using the fixed initial interview summary structure for completed intake notes.",
        }

    notice = "Using the pre-interview intake guide mode."
    if clue_summaries:
        notice = "Using the pre-interview intake guide mode with prefill from known clues: " + ", ".join(clue_summaries) + "."
    return {
        "workflow_mode": "intake_prep",
        "workflow_mode_label": "Initial interview prep",
        "workflow_mode_notice": notice,
    }


def describe_w1_summary_brief(payload):
    workflow = str(payload.get("detected_workflow") or payload.get("workflow") or "").upper()
    if workflow != "W1":
        return None
    w1_mode = (
        payload.get("w1_mode")
        or ((payload.get("metadata") or {}).get("w1_mode") if isinstance(payload.get("metadata"), dict) else None)
    )
    if w1_mode != "initial_interview_summary":
        return None
    structured_output = payload.get("structured_output")
    if not isinstance(structured_output, dict):
        return None
    sections = structured_output.get("sections")
    if not isinstance(sections, list):
        return None

    by_id = {
        str(section.get("id")): section
        for section in sections
        if isinstance(section, dict) and section.get("id")
    }
    main_distress = by_id.get("main_distress", {})
    risk_crisis = by_id.get("risk_crisis", {})
    biggest_gap = next(
        (
            item
            for item in (main_distress.get("unclear_or_missing") or []) + (risk_crisis.get("unclear_or_missing") or [])
            if str(item).strip()
        ),
        "",
    )
    return {
        "w1_summary_brief": {
            "main_distress": next((item for item in main_distress.get("known_facts", []) if str(item).strip()), ""),
            "risk_highlight": next((item for item in risk_crisis.get("known_facts", []) if str(item).strip()), ""),
            "follow_up_priority": next((item for item in risk_crisis.get("follow_up_questions", []) if str(item).strip()), ""),
            "biggest_gap": biggest_gap,
        }
    }


def describe_w3_record_brief(payload):
    workflow = str(payload.get("detected_workflow") or payload.get("workflow") or "").upper()
    if workflow != "W3":
        return None
    structured_output = payload.get("structured_output")
    if not isinstance(structured_output, dict):
        return None
    sections = structured_output.get("sections")
    if not isinstance(sections, list):
        return None

    by_id = {
        str(section.get("id") or "").strip().lower(): section
        for section in sections
        if isinstance(section, dict)
    }
    risk_change = structured_output.get("risk_change") if isinstance(structured_output.get("risk_change"), dict) else {}
    next_focus = structured_output.get("next_session_focus")
    if not isinstance(next_focus, list):
        next_focus = []

    def first_text(*section_ids):
        for section_id in section_ids:
            section = by_id.get(section_id)
            if not isinstance(section, dict):
                continue
            text = str(section.get("content") or "").strip()
            if text:
                return text
        return ""

    record_format = str(structured_output.get("record_format") or "generic").strip() or "generic"
    return {
        "w3_record_brief": {
            "record_format": record_format,
            "behavior_highlight": first_text("behavior", "data", "subjective", "theme", "client_status"),
            "intervention_highlight": first_text("intervention", "objective"),
            "risk_highlight": str(risk_change.get("content") or first_text("risk_change")).strip(),
            "next_focus": next((item for item in next_focus if str(item).strip()), ""),
        }
    }


def route_notice_for(workflow, route_status, top_candidates):
    label = workflow_label(workflow)
    if route_status == "fallback":
        return (
            "No clear counselor task was detected; defaulted to "
            f"{label} to organize known facts, gaps, and boundaries safely."
        )
    if route_status == "mixed_signals":
        candidate_ids = [item["workflow"] for item in top_candidates[:2]]
        if candidate_ids == ["W6", "W5"]:
            return (
                "Detected both roadmap and next-session cues; routed to Counseling roadmap "
                "because the request asked for several sessions or later phases."
            )
        if candidate_ids == ["W5", "W6"]:
            return (
                "Detected both next-session and roadmap cues; routed to Next-session plan "
                "because the request limited scope to one upcoming session rather than a broader roadmap."
            )
        if candidate_ids == ["W3", "W1"]:
            return (
                "Detected both intake-preparation and post-interview record cues; routed to "
                "Session note because the request mentioned notes, record language, or follow-up from today."
            )
        if candidate_ids == ["W1", "W3"]:
            return (
                "Detected both initial-interview summary and session-record cues; routed to "
                "Initial interview because the request asked for the fixed intake summary/template rather than a counseling record."
            )
        if candidate_ids == ["W2", "W3"]:
            return (
                "Detected both case-background and session-record cues; routed to "
                "Case background because the request asked for BPS or supervision organization rather than a counseling record."
            )
        if candidate_ids == ["W2", "W4"]:
            return (
                "Detected both case-background and conceptualization cues; routed to "
                "Case background because the request asked for supervision or BPS organization rather than a full case conceptualization."
            )
        if candidate_ids == ["W2", "W1"]:
            return (
                "Detected both completed-intake-summary and case-background cues; routed to "
                "Case background because the request asked for supervision or BPS organization instead of keeping the fixed initial interview summary template."
            )
        if candidate_ids == ["W5", "W3"]:
            return (
                "Detected both next-session planning and session-record cues; routed to "
                "Next-session plan because the request explicitly asked for one upcoming session rather than record formatting."
            )
        if candidate_ids == ["W6", "W3"]:
            return (
                "Detected both roadmap and session-record cues; routed to "
                "Counseling roadmap because the request used today's notes only as source material for several sessions or later phases."
            )
        if candidate_ids == ["W4", "W3"]:
            return (
                "Detected both conceptualization and session-record cues; routed to "
                "Conceptualization because the request asked for framework-based hypotheses rather than counseling-record formatting."
            )
        if candidate_ids == ["W3", "W4"]:
            return (
                "Detected both session-record and conceptualization cues; routed to "
                "Session note because the request still prioritized record-style documentation over framework-based hypotheses."
            )
        return f"Detected overlapping counselor tasks; routed to {label} based on the strongest cues."
    return f"Automatic routing matched {label}."


def summarize_routing_reasons(top_candidates):
    if not top_candidates:
        return ""
    fragments = []
    for item in top_candidates[:2]:
        fragment = f"{item['workflow']} {item['label']} (score {item['score']}"
        if item["positive_score"] != item["score"]:
            fragment += f", cues {item['positive_score']}"
        fragment += ")"
        fragments.append(fragment)
    return "Top route cues: " + " > ".join(fragments)


def has_negated_record_format(text):
    patterns = NEGATED_RECORD_FORMAT_PATTERNS + EXTRA_NEGATED_RECORD_FORMAT_PATTERNS
    return any(re.search(pattern, text) for pattern in patterns)


def has_negated_roadmap_scope(text):
    patterns = [
        r"do not expand into.*roadmap",
        r"don't expand into.*roadmap",
        r"not a roadmap",
        r"don't do a roadmap",
        r"do not do a roadmap",
        r"rather than (a )?(multi-session|multi session|phased roadmap|roadmap)",
        r"instead of (a )?(multi-session|multi session|phased roadmap|roadmap)",
        r"only the next (counseling )?session.*(?:not|don't|do not).*(?:roadmap|later phases|multi-session|multi session)",
        r"next session.*(?:not|don't|do not).*(?:roadmap|later phases|multi-session|multi session)",
        r"\u4e0d\u8981.*roadmap",
        r"\u4e0d\u505a.*roadmap",
        r"\u4e0d\u8981.*\u591a\u9636\u6bb5",
        r"\u4e0d\u505a.*\u591a\u9636\u6bb5",
        r"\u5148\u4e0d\u8981.*roadmap",
        r"\u53ea\u89c4\u5212.*next session.*\u4e0d\u8981.*roadmap",
    ]
    return any(re.search(pattern, text) for pattern in patterns)


def has_negated_conceptualization_scope(text):
    patterns = [
        r"not a case conceptualization",
        r"not case conceptualization",
        r"do not turn it into a case conceptualization",
        r"don't turn it into a case conceptualization",
        r"do not turn this into a case conceptualization",
        r"don't turn this into a case conceptualization",
        r"not a formulation",
        r"do not write.*conceptualization",
        r"don't write.*conceptualization",
        r"rather than (a )?(case conceptualization|conceptualization|formulation)",
        r"instead of (a )?(case conceptualization|conceptualization|formulation)",
        r"\u4e0d\u8981.*\u6982\u5ff5\u5316",
        r"\u4e0d\u505a.*\u6982\u5ff5\u5316",
        r"\u4e0d\u5199\u6210.*\u6982\u5ff5\u5316",
        r"\u5148\u4e0d\u505a.*\u6982\u5ff5\u5316",
        r"\u53ea\u505a.*(?:bps|case background).*\u4e0d\u8981.*\u6982\u5ff5\u5316",
    ]
    return any(re.search(pattern, text) for pattern in patterns)


def has_negated_initial_interview_summary_scope(text):
    patterns = [
        r"do not keep.*fixed initial interview summary template",
        r"don't keep.*fixed initial interview summary template",
        r"do not keep.*usual initial interview summary",
        r"don't keep.*usual initial interview summary",
        r"do not keep.*regular initial interview summary",
        r"don't keep.*regular initial interview summary",
        r"do not keep.*initial interview summary",
        r"don't keep.*initial interview summary",
        r"not the fixed initial interview summary template",
        r"not the usual initial interview summary",
        r"not the regular initial interview summary",
        r"not the regular intake summary",
        r"rather than (the )?(fixed )?(initial interview summary|intake summary) template",
        r"rather than (the )?(usual )?(initial interview summary|intake summary)",
        r"rather than (the )?(regular )?(initial interview summary|intake summary)( form| format)?",
        r"instead of (the )?(fixed )?(initial interview summary|intake summary) template",
        r"instead of (leaving it in )?(the )?(usual )?(initial interview summary|intake summary)( format)?",
        r"instead of (leaving it in )?(the )?(regular )?(initial interview summary|intake summary)( form| format)?",
        r"do not use.*fixed initial interview summary template",
        r"don't use.*fixed initial interview summary template",
        r"do not use.*initial interview summary format",
        r"don't use.*initial interview summary format",
        r"do not use.*regular initial interview summary",
        r"don't use.*regular initial interview summary",
        r"do not leave it in.*regular initial interview summary",
        r"don't leave it in.*regular initial interview summary",
        r"not the standard initial interview summary risk block",
        r"not the standard intake summary risk block",
        r"do not leave it in.*standard initial interview summary risk block",
        r"don't leave it in.*standard initial interview summary risk block",
        r"instead of (the )?standard initial interview summary risk block",
        r"instead of (the )?standard intake summary risk block",
        r"\u4e0d\u8981.*(?:\u653e\u56de|\u653e\u5728|\u5199\u56de).*(?:standard )?initial interview summary risk block",
        r"\u4e0d\u8981.*(?:\u653e\u56de|\u653e\u5728|\u5199\u56de).*(?:standard )?intake summary risk block",
        r"\u4e0d\u8981.*\u56fa\u5b9a\u521d\u8bbf\u603b\u7ed3\u6a21\u677f",
        r"\u4e0d\u8981.*\u521d\u8bbf\u603b\u7ed3\u6a21\u677f",
        r"\u800c\u4e0d\u662f.*\u56fa\u5b9a\u521d\u8bbf\u603b\u7ed3\u6a21\u677f",
        r"\u4e0d\u8981\u7ee7\u7eed\u6309.*\u56fa\u5b9a\u521d\u8bbf\u603b\u7ed3\u6a21\u677f",
        r"\u4e0d\u8981.*\u6309.*\u5e38\u89c4\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981.*\u6309.*\u901a\u5e38\u7684?\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981.*\u521d\u8bbf\u603b\u7ed3\u683c\u5f0f",
        r"\u522b\u518d.*\u6309.*\u521d\u8bbf\u603b\u7ed3",
        r"\u522b.*\u5199\u6210.*\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981\u8fd8\u662f.*\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981\u6cbf\u7528.*\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981.*\u6807\u51c6\u521d\u8bbf\u603b\u7ed3.*\u98ce\u9669\u680f",
        r"\u4e0d\u8981.*\u5e38\u89c4\u521d\u8bbf\u603b\u7ed3.*\u98ce\u9669\u680f",
        r"\u4e0d\u8981.*\u98ce\u9669\u680f.*\u521d\u8bbf\u603b\u7ed3",
        r"\u4e0d\u8981\u6cbf\u7528.*\u521d\u8bbf\u603b\u7ed3.*\u98ce\u9669\u680f",
    ]
    return any(re.search(pattern, text) for pattern in patterns)


def is_explicit_w1_prep_with_summary_negation(text):
    text = str(text or "").strip().lower()
    prep_requested = any(
        re.search(pattern, text)
        for pattern in [
            r"(?:准备|制定|生成|列出).*(?:首次访谈|首访|初访).*(?:提纲|问题|清单)",
            r"(?:首次访谈|首访|初访).*(?:准备|提纲|问题清单)",
            r"(?:prepare|create).*(?:first|initial) interview.*(?:guide|outline|questions|checklist)",
        ]
    )
    summary_negated = any(
        re.search(pattern, text)
        for pattern in [
            r"(?:不要|别|并非|不是).{0,12}(?:写成|整理成|生成)?\s*(?:初访总结|首访总结)",
            r"(?:do not|don't|not).{0,20}(?:write|make|turn|as)?.{0,12}(?:initial|first) interview summary",
        ]
    )
    return prep_requested and summary_negated


def prepare_w1_runner_input(text, w1_mode):
    if w1_mode != "intake_prep" or not is_explicit_w1_prep_with_summary_negation(text):
        return text
    cleaned = re.sub(
        r"(?:也)?(?:不要|别|并非|不是).{0,12}(?:写成|整理成|生成)?\s*(?:初访总结|首访总结)[。；;，,]?",
        "",
        str(text),
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"首次访谈|首访", "访谈前", cleaned)
    return cleaned.rstrip() + " 请仅输出访谈前准备提纲。"


def requests_word_artifact(text):
    return bool(
        re.search(
            r"(?:word|\.docx|可编辑文档|可编辑的文档|文档下载|下载文档)",
            str(text or ""),
            flags=re.IGNORECASE,
        )
    )


def detect_workflow_details(user_input):
    text = str(user_input or "").strip().lower()
    scores = {workflow: 0 for workflow in ROUTING_RULES}
    positive_scores = {workflow: 0 for workflow in ROUTING_RULES}
    reasons = {workflow: [] for workflow in ROUTING_RULES}

    for workflow, config in ROUTING_RULES.items():
        for pattern, weight in config["positive"]:
            if re.search(pattern, text):
                scores[workflow] += weight
                positive_scores[workflow] += weight
                reasons[workflow].append(f"+{weight}:{pattern}")
        for pattern, weight in config["negative"]:
            if re.search(pattern, text):
                scores[workflow] -= weight
                reasons[workflow].append(f"-{weight}:{pattern}")

    negated_record_format = has_negated_record_format(text)
    negated_roadmap_scope = has_negated_roadmap_scope(text)
    negated_conceptualization_scope = has_negated_conceptualization_scope(text)
    negated_initial_interview_summary_scope = has_negated_initial_interview_summary_scope(text)
    if negated_record_format and positive_scores.get("W3", 0) > 0:
        if positive_scores.get("W1", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:negated_record_format_with_initial_interview_summary")
        if positive_scores.get("W2", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:negated_record_format_with_case_background")
        if positive_scores.get("W4", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:negated_record_format_with_case_conceptualization")
        if positive_scores.get("W5", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:negated_record_format_with_next_session_plan")
        if positive_scores.get("W6", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:session_note_as_source_material_for_counseling_roadmap")
    if negated_roadmap_scope and positive_scores.get("W6", 0) > 0 and positive_scores.get("W5", 0) > 0:
        scores["W6"] -= 8
        reasons["W6"].append("-8:negated_roadmap_scope_with_next_session_plan")
    if negated_conceptualization_scope and positive_scores.get("W4", 0) > 0 and positive_scores.get("W2", 0) > 0:
        scores["W4"] -= 8
        reasons["W4"].append("-8:negated_conceptualization_scope_with_case_background")
        if positive_scores.get("W3", 0) > 0:
            scores["W3"] -= 5
            reasons["W3"].append("-5:session_note_as_source_material_for_case_background")
    if negated_initial_interview_summary_scope and positive_scores.get("W1", 0) > 0 and positive_scores.get("W2", 0) > 0:
        scores["W1"] -= 8
        reasons["W1"].append("-8:negated_initial_interview_summary_scope_with_case_background")

    ranked = sorted(scores.items(), key=lambda item: (item[1], item[0] == "W2"), reverse=True)
    winner = ranked[0]
    runner_up = ranked[1] if len(ranked) > 1 else (None, 0)
    workflow = winner[0] if winner[1] > 0 else "W2"
    route_status = "clear"
    if winner[1] <= 0:
        route_status = "fallback"
    elif runner_up[1] > 0 and abs(winner[1] - runner_up[1]) <= 2:
        route_status = "mixed_signals"
    elif workflow == "W6" and positive_scores.get("W5", 0) > 0:
        route_status = "mixed_signals"
    elif workflow == "W5" and positive_scores.get("W6", 0) > 0:
        route_status = "mixed_signals"
    elif workflow == "W3" and positive_scores.get("W1", 0) > 0:
        route_status = "mixed_signals"
    elif workflow == "W1" and positive_scores.get("W3", 0) > 0:
        route_status = "mixed_signals"
    elif workflow == "W2" and positive_scores.get("W3", 0) > 0 and negated_record_format:
        route_status = "mixed_signals"
    elif workflow == "W2" and positive_scores.get("W4", 0) > 0 and negated_conceptualization_scope:
        route_status = "mixed_signals"
    elif workflow == "W2" and positive_scores.get("W1", 0) > 0 and negated_initial_interview_summary_scope:
        route_status = "mixed_signals"
    elif workflow == "W4" and positive_scores.get("W3", 0) > 0:
        route_status = "mixed_signals"
    elif workflow == "W5" and positive_scores.get("W3", 0) > 0 and negated_record_format:
        route_status = "mixed_signals"
    top_candidates = [
        {
            "workflow": workflow_id,
            "label": workflow_label(workflow_id),
            "score": scores.get(workflow_id, 0),
            "positive_score": positive_scores.get(workflow_id, 0),
        }
        for workflow_id, _positive_score in sorted(positive_scores.items(), key=lambda item: item[1], reverse=True)[:3]
        if positive_scores.get(workflow_id, 0) > 0
    ]
    if negated_roadmap_scope and workflow == "W5":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W5",
                item["workflow"] == "W6",
                item["positive_score"],
            ),
            reverse=True,
        )
    if negated_record_format and workflow == "W4":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W4",
                item["workflow"] == "W3",
                item["score"],
                item["positive_score"],
            ),
            reverse=True,
        )
    if negated_record_format and workflow == "W5":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W5",
                item["workflow"] == "W3",
                item["score"],
                item["positive_score"],
            ),
            reverse=True,
        )
    if negated_record_format and workflow == "W6":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W6",
                item["workflow"] == "W3",
                item["score"],
                item["positive_score"],
            ),
            reverse=True,
        )
    if negated_conceptualization_scope and workflow == "W2":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W2",
                item["workflow"] == "W4",
                item["score"],
                item["positive_score"],
            ),
            reverse=True,
        )
    if negated_initial_interview_summary_scope and workflow == "W2":
        top_candidates.sort(
            key=lambda item: (
                item["workflow"] == "W2",
                item["workflow"] == "W1",
                item["score"],
                item["positive_score"],
            ),
            reverse=True,
        )
    details = {
        "workflow": workflow,
        "score": scores.get(workflow, 0),
        "scores": scores,
        "reasons": reasons.get(workflow, []),
        "route_status": route_status,
        "route_notice": route_notice_for(workflow, route_status, top_candidates),
        "top_candidates": top_candidates,
        "routing_reasons_summary": summarize_routing_reasons(top_candidates),
    }
    if workflow == "W1":
        details["w1_mode"] = (
            "intake_prep"
            if is_explicit_w1_prep_with_summary_negation(user_input)
            else detect_w1_mode(user_input)
        )
    return details


def detect_workflow(user_input):
    return detect_workflow_details(user_input)["workflow"]


def append_run_log(action, user_id=None, case_id=None, details=None):
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "action": action,
        "user_id": user_id,
        "case_id": case_id,
        "details": details or {},
    }
    with RUN_LOG_PATH.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def json_response(payload, status=200):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8"}
    return status, headers, body


def json_response_with_headers(payload, extra_headers, status=200):
    response_status, headers, body = json_response(payload, status=status)
    headers.update(extra_headers)
    return response_status, headers, body


def error_response(status, message, issues=None):
    payload = {"status": "error", "message": message}
    if issues is not None:
        payload["issues"] = issues
    return json_response(payload, status=status)


def contract_error_response(status, code, message, **extra):
    """Return a coded error for new HTTP contracts without changing legacy shapes."""
    payload = {"status": "error", "code": code, "message": message}
    payload.update(extra)
    return json_response(payload, status=status)


def request_is_https(handler):
    if handler is None:
        return False
    proto = str(handler.headers.get("X-Forwarded-Proto", "")).split(",", 1)[0].strip().lower()
    return proto == "https"


def cookie_header(token, max_age=604800, secure=False):
    secure_part = "; Secure" if secure else ""
    return (
        f"{SESSION_COOKIE}={token}; Path=/; Max-Age={max_age}; "
        f"HttpOnly; SameSite=Lax{secure_part}"
    )


def clear_cookie_header(secure=False):
    secure_part = "; Secure" if secure else ""
    return f"{SESSION_COOKIE}=; Path=/; Max-Age=0; HttpOnly; SameSite=Lax{secure_part}"


def cookie_token(handler):
    cookie = SimpleCookie(handler.headers.get("Cookie", ""))
    morsel = cookie.get(SESSION_COOKIE)
    return morsel.value if morsel else ""


def bearer_token(handler):
    header = str(handler.headers.get("Authorization", "")).strip()
    scheme, separator, token = header.partition(" ")
    if not separator or scheme.lower() != "bearer":
        return ""
    return token.strip()


def request_session_token(handler):
    return bearer_token(handler) or cookie_token(handler)


def current_user(handler):
    return STORE.session_user(request_session_token(handler))


def current_mobile_user(handler):
    return STORE.session_user(bearer_token(handler))


def env_flag(name, default=False):
    value = os.environ.get(name)
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def env_int(name, default=None, minimum=None):
    value = os.environ.get(name)
    if value is None or str(value).strip() == "":
        return default
    try:
        parsed = int(str(value).strip())
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer.") from exc
    if minimum is not None and parsed < minimum:
        raise ValueError(f"{name} must be at least {minimum}.")
    return parsed


def auth_config():
    invite_code = str(os.environ.get("WORKBENCH_SIGNUP_INVITE_CODE", "")).strip()
    signup_enabled = env_flag("WORKBENCH_ALLOW_SIGNUP", False) or bool(invite_code)
    return {
        "signup_enabled": signup_enabled,
        "invite_required": bool(invite_code),
    }


def workspace_policy():
    return {
        "max_upload_bytes": env_int("WORKBENCH_MAX_UPLOAD_BYTES", default=10 * 1024 * 1024, minimum=1),
        "retention_days": env_int("WORKBENCH_RETENTION_DAYS", default=None, minimum=1),
        "reset_enabled": True,
    }


def deployment_readiness():
    auth = auth_config()
    policy = workspace_policy()
    username = str(os.environ.get("WORKBENCH_USER", "demo")).strip() or "demo"
    password = str(os.environ.get("WORKBENCH_PASSWORD", "demo123") or "demo123")
    has_deepseek_key = bool(str(os.environ.get("DEEPSEEK_API_KEY", "")).strip())
    default_demo_credentials = username == "demo" and password == "demo123"
    checks = []

    checks.append(
        {
            "id": "deepseek_api",
            "label": "DeepSeek model access",
            "status": "pass" if has_deepseek_key else "fail",
            "detail": (
                "DEEPSEEK_API_KEY is configured for live workflow runs."
                if has_deepseek_key
                else "Missing DEEPSEEK_API_KEY. Live workflow runs will fail on this deployment."
            ),
        }
    )

    auth_status = "pass"
    auth_detail = "Custom workspace credentials are configured for the operator account."
    if not str(os.environ.get("WORKBENCH_USER", "")).strip() or not str(os.environ.get("WORKBENCH_PASSWORD", "")).strip():
        auth_status = "fail"
        auth_detail = "WORKBENCH_USER and WORKBENCH_PASSWORD should both be set for hosted pilot access."
    if default_demo_credentials:
        auth_status = "fail"
        auth_detail = "Deployment is still using the default demo/demo123 login. Replace it before pilot use."
    checks.append(
        {
            "id": "operator_auth",
            "label": "Operator login",
            "status": auth_status,
            "detail": auth_detail,
        }
    )

    signup_status = "warn"
    signup_detail = "Signup is disabled. Operators can still use a shared workspace login."
    if auth["signup_enabled"] and auth["invite_required"]:
        signup_status = "pass"
        signup_detail = "Signup is enabled and protected by an invite code for isolated counselor workspaces."
    elif auth["signup_enabled"]:
        signup_status = "fail"
        signup_detail = "Signup is enabled without WORKBENCH_SIGNUP_INVITE_CODE. Add an invite code before public pilot access."
    checks.append(
        {
            "id": "workspace_signup",
            "label": "Workspace signup",
            "status": signup_status,
            "detail": signup_detail,
        }
    )

    retention_days = policy.get("retention_days")
    checks.append(
        {
            "id": "retention_window",
            "label": "Retention policy",
            "status": "pass" if retention_days else "warn",
            "detail": (
                f"Automatic pruning is enabled after {retention_days} day(s)."
                if retention_days
                else "No retention window is configured. Data pruning is manual only."
            ),
        }
    )

    checks.append(
        {
            "id": "storage_durability",
            "label": "Storage durability",
            "status": "warn",
            "detail": "Workspace data is stored in local service files and SQLite. Export backups frequently because redeploys or instance loss can remove data.",
        }
    )

    fail_count = sum(1 for item in checks if item["status"] == "fail")
    warn_count = sum(1 for item in checks if item["status"] == "warn")
    return {
        "pilot_ready": fail_count == 0,
        "summary": {
            "fail_count": fail_count,
            "warn_count": warn_count,
            "storage_backend": "local_filesystem",
        },
        "checks": checks,
    }


def require_user(handler):
    user = current_user(handler)
    if not user:
        return None, error_response(401, "Login required.")
    return user, None


def require_mobile_user(handler):
    user = current_mobile_user(handler)
    if not user:
        return None, mobile_error_response(401, "authentication_required", "Authentication required.")
    return user, None


def read_text_if_exists(path):
    return path.read_text(encoding="utf-8") if path.exists() else ""


def read_json_artifact(path, issues):
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        issues.append(
            {
                "level": "WARN",
                "path": path_for_ui(path),
                "message": f"Could not parse JSON artifact: {path.name}",
            }
        )
        return None


def path_for_ui(path):
    return str(path.resolve())


def is_relative_to(path, root):
    path = Path(path).resolve()
    root = Path(root).resolve()
    return path == root or root in path.parents


def require_run_file(run_dir_value, filename):
    run_dir = Path(str(run_dir_value)).resolve()
    if not run_dir.is_dir():
        raise FileNotFoundError("Run directory not found.")
    if not is_relative_to(run_dir, RUN_ROOT):
        raise PermissionError("Run directory is outside approved output directory.")
    target = run_dir / filename
    if not target.exists():
        raise FileNotFoundError(f"{filename} not found in run directory.")
    return run_dir, target


def active_upload_root():
    return getattr(STORE, "upload_root", UPLOAD_ROOT)


def user_upload_root(user_id):
    return active_upload_root() / f"user-{int(user_id)}"


def template_ref(kind, value):
    return f"{kind}:{value}"


def upload_template_ref(upload):
    return template_ref("upload", upload["id"])


def serialize_upload(upload):
    allowed_fields = (
        "id",
        "case_id",
        "original_name",
        "content_type",
        "size_bytes",
        "created_at",
        "purpose",
        "image_sha256",
        "source_sha256",
    )
    payload = {key: upload[key] for key in allowed_fields if key in upload}
    upload_id = payload.get("id")
    if upload.get("purpose", "template") == "template":
        payload["template_ref"] = upload_template_ref(upload)
    payload["download_url"] = (
        f"/api/uploads/{int(upload_id)}/download" if upload_id is not None else None
    )
    return payload


def demo_template_record(path):
    return {
        "id": path.stem,
        "title": path.stem,
        "template_ref": template_ref("demo", path.stem),
        "summary": "Bundled sample Word template stored in the repository docs directory.",
    }


def require_run_dir_access(user_id, run_dir):
    if not user_id:
        return
    for candidate in [run_dir, *run_dir.parents]:
        record = STORE.get_run_artifact(int(user_id), str(candidate))
        if record:
            return
        if candidate == RUN_ROOT:
            break
    raise PermissionError("Run directory is not available for this account.")


def resolve_demo_template_path(template_id):
    for path in sorted(DOCS_ROOT.glob("*.docx")):
        if path.stem == template_id:
            return path.resolve()
    raise FileNotFoundError("Template file not found.")


def resolve_template_path(path_value=None, user_id=None, allow_run_root=False, template_ref=None):
    if template_ref:
        kind, _, value = str(template_ref).partition(":")
        if not kind or not value:
            raise ValueError("template_ref must use the format kind:value.")
        if kind == "upload":
            if not user_id:
                raise PermissionError("Uploaded templates require an authenticated account.")
            upload = STORE.get_upload(int(user_id), int(value))
            if not upload:
                raise PermissionError("Template is not available for this account.")
            if upload.get("purpose", "template") != "template":
                raise ValueError("Source materials cannot be used as templates.")
            candidate = Path(upload["stored_path"]).resolve()
        elif kind == "demo":
            candidate = resolve_demo_template_path(value)
        else:
            raise ValueError("Unknown template_ref kind.")
    else:
        candidate = Path(str(path_value)).resolve()
    if user_id and any(item.get("purpose", "template") != "template" and Path(item["stored_path"]).resolve() == candidate
                       for item in STORE.list_uploads(int(user_id))):
        raise ValueError("Source materials cannot be used as templates.")
    if not candidate.is_file():
        raise FileNotFoundError("Template file not found.")
    if not user_id and not allow_run_root:
        return candidate
    allowed_roots = [DOCS_ROOT.resolve()]
    if user_id:
        allowed_roots.append(user_upload_root(user_id).resolve())
    if allow_run_root:
        allowed_roots.append(RUN_ROOT.resolve())
    if not any(is_relative_to(candidate, root) for root in allowed_roots):
        raise ValueError("Template path must stay inside approved template directories.")
    return candidate


def optional_run_dir(run_dir_value, workflow_id="TEMPLATE", user_id=None):
    if run_dir_value:
        run_dir = Path(str(run_dir_value)).resolve()
        if not run_dir.is_dir():
            raise FileNotFoundError("Run directory not found.")
        if not is_relative_to(run_dir, RUN_ROOT):
            raise PermissionError("Run directory is outside approved output directory.")
        require_run_dir_access(user_id, run_dir)
        return run_dir
    return create_run_dir(run_root=RUN_ROOT, workflow_id=workflow_id)


def apply_output_style(user_input, style="default", custom_style=""):
    style = style if style in AGENT_STYLE_INSTRUCTIONS else "default"
    instruction = custom_style.strip() if style == "custom" else AGENT_STYLE_INSTRUCTIONS[style]
    if not instruction:
        return user_input
    return (
        f"{user_input.strip()}\n\n"
        f"\u8f93\u51fa\u98ce\u683c\u8981\u6c42 / Output style requirement: {instruction}"
    )


def resolve_download_path(path_value, allowed_roots=None):
    allowed_roots = allowed_roots or [RUN_ROOT]
    candidate = Path(str(path_value)).resolve()
    if not candidate.is_file():
        raise FileNotFoundError(str(candidate))
    if not any(is_relative_to(candidate, root) for root in allowed_roots):
        raise ValueError("Download path is outside approved output directories.")
    return candidate


def directory_size(path):
    total = 0
    root = Path(path)
    if not root.exists():
        return 0
    if root.is_file():
        return root.stat().st_size
    for item in root.rglob("*"):
        if item.is_file():
            total += item.stat().st_size
    return total


def safe_content_disposition(filename):
    cleaned = "".join(
        ch if 32 <= ord(ch) < 127 and ch not in {'"', "\\", ";"} else "_"
        for ch in filename
    )
    cleaned = cleaned or "download"
    encoded = quote(filename, safe="")
    return f"attachment; filename=\"{cleaned}\"; filename*=UTF-8''{encoded}"


def authorize_download_path(candidate, user=None):
    upload_root = active_upload_root()
    if is_relative_to(candidate, upload_root):
        if not user:
            raise PermissionError("Download file is not available for this account.")
        if not is_relative_to(candidate, user_upload_root(user["id"])):
            raise PermissionError("Download file is not available for this account.")
        return

    if is_relative_to(candidate, RUN_ROOT):
        if not user:
            return
        require_run_dir_access(user["id"], candidate.parent if candidate.is_file() else candidate)
        return

    raise PermissionError("Download file is not available for this account.")


def load_run_payload(result):
    run_dir = result.run_dir
    issues = []
    structured_output = read_json_artifact(run_dir / "structured_output.json", issues)
    structured_check = read_json_artifact(run_dir / "structured_check.json", issues)
    safety_check = read_json_artifact(run_dir / "safety_check.json", issues)
    metadata = read_json_artifact(run_dir / "metadata.json", issues)
    docx_check = read_json_artifact(run_dir / "docx_check.json", issues)
    docx_path = run_dir / "output.docx"

    payload = {
        "status": result.status,
        "workflow": result.workflow_id,
        "run_dir": path_for_ui(run_dir),
        "clean_output": read_text_if_exists(run_dir / "clean_output.md"),
        "raw_output": read_text_if_exists(run_dir / "raw_output.txt"),
        "structured_output": structured_output,
        "structured_check": structured_check,
        "safety_check": safety_check,
        "metadata": metadata,
        "docx": {
            "status": (
                docx_check["status"]
                if isinstance(docx_check, dict) and "status" in docx_check
                else "skipped"
            ),
            "path": path_for_ui(docx_path) if docx_path.exists() else None,
            "filename": docx_path.name if docx_path.exists() else None,
            "download_url": f"/files/{quote(path_for_ui(docx_path), safe='')}" if docx_path.exists() else None,
            "check": docx_check,
        },
        "issues": issues,
    }
    payload.update(run_validation_summary(payload))
    mode_summary = describe_workflow_mode(payload)
    if mode_summary:
        payload.update(mode_summary)
    summary_brief = describe_w1_summary_brief(payload)
    if summary_brief:
        payload.update(summary_brief)
    w3_record_brief = describe_w3_record_brief(payload)
    if w3_record_brief:
        payload.update(w3_record_brief)
    return payload


def available_run_files(run_dir):
    files = {}
    for key, filename in RUN_ARTIFACT_FILE_NAMES.items():
        path = run_dir / filename
        if path.exists():
            files[key] = path_for_ui(path)
    return files


WEB_DOWNLOAD_ARTIFACT_KEYS = (
    "docx",
    "filled_template",
    "case_export",
    "workspace_backup",
)


def _web_run_id(value):
    run_id = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", run_id):
        return ""
    return run_id


def find_web_run_record(user_id, run_id):
    run_id = _web_run_id(run_id)
    if not run_id:
        return None
    for record in STORE.list_run_artifacts(user_id, limit=None):
        run_dir = Path(str(record.get("run_dir") or "")).resolve()
        if run_dir.name == run_id and is_relative_to(run_dir, RUN_ROOT):
            return record
    return None


def run_artifact_path(run_dir, artifact_key, record=None):
    run_dir = Path(run_dir).resolve()
    if artifact_key in {"docx", "filled_template"}:
        return run_dir / RUN_ARTIFACT_FILE_NAMES[artifact_key]
    workflow = str((record or {}).get("workflow") or "")
    if artifact_key == "case_export":
        if workflow and workflow != "CASE-EXPORT":
            return None
        candidates = sorted(run_dir.glob("case-*-package.zip"))
    elif artifact_key == "workspace_backup":
        if workflow and workflow != "WORKSPACE-BACKUP":
            return None
        candidates = sorted(run_dir.glob("workspace-backup-*.zip"))
    else:
        return None
    return candidates[0] if len(candidates) == 1 else None


def visible_run_downloads(run_dir, run_id, record=None):
    run_dir = Path(run_dir).resolve()
    run_id = _web_run_id(run_id)
    if not run_id:
        return {}, []
    downloads = {}
    filenames = []
    for key in WEB_DOWNLOAD_ARTIFACT_KEYS:
        target = run_artifact_path(run_dir, key, record=record)
        if target and target.is_file():
            filenames.append(target.name)
            downloads[key] = f"/api/runs/{quote(run_id, safe='')}/artifacts/{key}"
    return downloads, filenames


def summarize_run_artifact(record):
    run_dir = Path(record["run_dir"]).resolve()
    downloads, filenames = visible_run_downloads(run_dir, run_dir.name, record=record)
    validation = run_validation_summary({
        "metadata": read_json_artifact(run_dir / "metadata.json", []),
        "structured_check": read_json_artifact(run_dir / "structured_check.json", []),
        "structured_output": read_json_artifact(run_dir / "structured_output.json", []),
        "safety_check": read_json_artifact(run_dir / "safety_check.json", []),
    })
    if validation["status"] == "error":
        downloads, filenames = {}, []
    return {
        "run_id": run_dir.name,
        "case_id": record.get("case_id"),
        "workflow": str(record.get("workflow") or ""),
        "created_at": record.get("created_at"),
        "available_files": filenames,
        "download_files": downloads,
        **validation,
    }


def load_saved_run_payload(run_record):
    run_dir = Path(run_record["run_dir"]).resolve()
    if not run_dir.is_dir():
        raise FileNotFoundError("Run directory not found.")
    result = AgentRunResult(run_record.get("workflow") or "UNKNOWN", "success", run_dir)
    payload = load_run_payload(result)
    payload["available_files"] = available_run_files(run_dir)
    payload["source_action"] = run_record.get("source_action") or ""
    payload["created_at"] = run_record.get("created_at")
    payload["run_name"] = run_dir.name
    payload["run_id"] = run_dir.name
    return payload


RUN_ERROR_MESSAGES = {
    "output_truncated": "生成内容超过本次输出长度，结果未完整保存。输入仍保留，可缩小整理范围后重试。",
    "completion_marker_missing": "模型返回内容不完整，未确认生成结束。输入仍保留，可以重试。",
    "structured_output_invalid": "生成结果未通过完整性校验，尚不能作为完整记录使用。输入仍保留，可以重试。",
    "response_incomplete": "接收模型回复时连接中断，本次未取得完整结果。输入仍保留，可以重试。",
    "request_timeout": "等待模型回复超时，本次未取得完整结果。输入仍保留，可以稍后重试。",
    "api_error": "模型服务暂时未能完成请求。输入仍保留，可以稍后重试。",
    "malformed_response": "模型服务返回了无法读取的结果。输入仍保留，可以重试。",
    "provider_incomplete": "模型服务未完成本次输出，尚无完整记录。请检查输入或稍后再试。",
    "validation_failed": "结果检查未能完成，尚不能作为完整记录使用。请联系维护人员检查。",
    "output_empty": "模型未返回正文，尚无可用结果。输入仍保留，可以重试。",
}


def run_validation_summary(payload):
    """Use retained validation evidence for both new responses and old history."""
    metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
    structured = payload.get("structured_check") if isinstance(payload.get("structured_check"), dict) else {}
    safety = payload.get("safety_check") if isinstance(payload.get("safety_check"), dict) else {}
    validation = {
        "structured_status": structured.get("status", metadata.get("structured_status")),
        "safety_status": safety.get("status", metadata.get("safety_status")),
        "rubric_status": safety.get("rubric_status", metadata.get("rubric_status")),
        "output_complete": metadata.get("output_complete"),
        "completion_marker_found": metadata.get("completion_marker_found"),
    }
    status = str(metadata.get("status") or payload.get("status") or "success")
    code = metadata.get("error_code")
    if code not in RUN_ERROR_MESSAGES:
        code = None
    if metadata.get("finish_reason") == "length":
        code = "output_truncated"
    elif validation["structured_status"] == "FAIL":
        code = code or "structured_output_invalid"
    elif validation["completion_marker_found"] is False:
        code = code or "completion_marker_missing"
    elif validation["output_complete"] is False:
        code = code or "structured_output_invalid"
    elif metadata.get("structured") and status == "success" and not isinstance(payload.get("structured_output"), dict):
        code = "structured_output_invalid"
    if status == "validating":
        code = code or "validation_failed"
    if status in {"error", "api_error"}:
        code = code or "api_error"
    if code:
        validation["output_complete"] = False
        retryable = bool(metadata.get("retryable", code != "validation_failed"))
        message = RUN_ERROR_MESSAGES[code]
        if code == "api_error" and not retryable:
            message = "模型服务未接受本次请求。输入仍保留，请检查服务配置或联系维护人员。"
        return {"status": "error", "validation": validation, "error_code": code,
                "retryable": retryable, "message": message}
    if "FAIL" in (validation["safety_status"], validation["rubric_status"]):
        return {"status": "needs_review", "validation": validation, "retryable": False,
                "message": "结果已生成，但检查发现需要人工复核的内容；请核对后再使用。"}
    return {"status": status, "validation": validation, "retryable": False}


def run_output_is_incomplete(run_dir):
    """Apply retained generation evidence without rejecting unknown legacy runs."""
    root = Path(run_dir)
    return run_validation_summary({
        "metadata": read_json_artifact(root / "metadata.json", []),
        "structured_check": read_json_artifact(root / "structured_check.json", []),
        "structured_output": read_json_artifact(root / "structured_output.json", []),
    })["status"] == "error"


def product_run_payload(payload):
    """Serialize only the fields intentionally exposed by the regular Web product."""
    source = payload if isinstance(payload, dict) else {}
    allowed_fields = (
        "status",
        "workflow",
        "run_id",
        "case_id",
        "clean_output",
        "structured_output",
        "detected_workflow",
        "requested_workflow",
        "route_status",
        "route_notice",
        "w1_mode",
        "workflow_mode",
        "workflow_mode_label",
        "workflow_mode_notice",
        "w1_summary_brief",
        "w3_record_brief",
        "created_at",
        "validation",
        "error_code",
        "retryable",
        "message",
    )
    result = {key: source[key] for key in allowed_fields if key in source}
    result["model_attribution"] = run_model_attribution(source.get("metadata"))

    run_id = _web_run_id(source.get("run_id"))
    if run_id:
        result["run_id"] = run_id
    else:
        result.pop("run_id", None)
    docx = source.get("docx") if isinstance(source.get("docx"), dict) else {}
    filename = str(docx.get("filename") or "").strip()
    if filename != RUN_ARTIFACT_FILE_NAMES["docx"] or result.get("status") == "error":
        filename = None
    result["docx"] = {
        "status": str(docx.get("status") or "skipped"),
        "filename": filename,
        "download_url": (
            f"/api/runs/{quote(run_id, safe='')}/artifacts/docx"
            if run_id and filename
            else None
        ),
    }

    internal_files = source.get("available_files")
    if isinstance(internal_files, dict):
        keys = set(internal_files)
        visible_keys = [key for key in WEB_DOWNLOAD_ARTIFACT_KEYS if key in keys and result.get("status") != "error"]
        result["available_files"] = [RUN_ARTIFACT_FILE_NAMES[key] for key in visible_keys]
        result["download_files"] = {
            key: f"/api/runs/{quote(run_id, safe='')}/artifacts/{key}"
            for key in visible_keys
            if run_id
        }
    return result


def handle_api_run(payload):
    requested_workflow = str(payload.get("workflow") or "AUTO")
    user_input = payload.get("input", "")
    if not str(user_input).strip():
        return error_response(400, "Input is required.")
    resolved_case_id = None
    if payload.get("case_id") not in (None, ""):
        try:
            resolved_case_id = int(payload.get("case_id"))
        except (TypeError, ValueError):
            return error_response(400, "case_id must be an integer.")
        if payload.get("user_id") and not STORE.get_case(int(payload["user_id"]), resolved_case_id):
            return error_response(404, "Case not found.")
    route_details = detect_workflow_details(user_input) if requested_workflow == "AUTO" else {
        "workflow": requested_workflow,
        "score": None,
        "scores": {},
        "reasons": [],
        "route_status": "manual",
        "route_notice": f"Workflow manually selected: {workflow_label(requested_workflow)}.",
        "top_candidates": [],
        "routing_reasons_summary": "",
    }
    workflow = route_details["workflow"]
    user_input = apply_output_style(
        str(user_input),
        style=str(payload.get("output_style") or "default"),
        custom_style=str(payload.get("custom_output_style") or ""),
    )

    structured = bool(payload.get("structured", True))
    render_docx = bool(payload.get("render_docx", False)) or requests_word_artifact(user_input)
    dry_run = bool(payload.get("dry_run", False))
    user_input = prepare_w1_runner_input(user_input, route_details.get("w1_mode")) if workflow == "W1" else user_input

    try:
        result = run_agent_once(
            workflow,
            inline_input=user_input,
            dry_run=dry_run,
            structured=structured or render_docx,
            docx=render_docx,
        )
        response_payload = load_run_payload(result)
        if payload.get("user_id"):
            user_id = int(payload["user_id"])
            STORE.register_run_artifact(
                user_id,
                path_for_ui(result.run_dir),
                workflow=workflow,
                case_id=resolved_case_id,
                source_action="workflow.run",
            )
            STORE.audit(
                user_id,
                resolved_case_id,
                "workflow.run",
                {
                    "workflow": workflow,
                    "requested_workflow": requested_workflow,
                    "routing_reasons": route_details.get("reasons", []),
                    "routing_reasons_summary": route_details.get("routing_reasons_summary", ""),
                    "run_dir": path_for_ui(result.run_dir),
                },
            )
            append_run_log(
                "workflow.run",
                user_id=user_id,
                case_id=resolved_case_id,
                details={
                    "workflow": workflow,
                    "requested_workflow": requested_workflow,
                    "routing_reasons": route_details.get("reasons", []),
                    "routing_reasons_summary": route_details.get("routing_reasons_summary", ""),
                    "status": response_payload["status"],
                    "run_dir": path_for_ui(result.run_dir),
                    "structured": structured or render_docx,
                    "render_docx": render_docx,
                    "dry_run": dry_run,
                },
            )
            if response_payload["status"] in {"success", "needs_review"}:
                try:
                    initialize_current_document_for_registered_run(
                        user_id, result.run_dir
                    )
                except (FileNotFoundError, OSError, ValueError, TypeError):
                    # The workflow result remains usable; GET /api/documents can retry
                    # initialization from the retained clean text.
                    pass
        response_payload["run_id"] = Path(result.run_dir).resolve().name
        response_payload["case_id"] = resolved_case_id
        response_payload["detected_workflow"] = workflow
        response_payload["requested_workflow"] = requested_workflow
        response_payload["routing_reasons"] = route_details.get("reasons", [])
        response_payload["routing_reasons_summary"] = route_details.get("routing_reasons_summary", "")
        response_payload["routing_scores"] = route_details.get("scores", {})
        response_payload["route_status"] = route_details.get("route_status")
        response_payload["route_notice"] = route_details.get("route_notice")
        response_payload["routing_candidates"] = route_details.get("top_candidates", [])
        response_payload["w1_mode"] = (
            (response_payload.get("metadata") or {}).get("w1_mode")
            or route_details.get("w1_mode")
        )
        mode_summary = describe_workflow_mode(response_payload)
        if mode_summary:
            response_payload.update(mode_summary)
        summary_brief = describe_w1_summary_brief(response_payload)
        if summary_brief:
            response_payload.update(summary_brief)
        w3_record_brief = describe_w3_record_brief(response_payload)
        if w3_record_brief:
            response_payload.update(w3_record_brief)
        return json_response(product_run_payload(response_payload))
    except AgentInputError as exc:
        return error_response(400, str(exc))
    except Exception as exc:
        print(f"Agent run failed: {exc}")
        return error_response(500, "Agent run failed.")


def handle_render_docx(payload):
    try:
        requested_run_id = _web_run_id(payload.get("run_id"))
        if payload.get("run_id") and not requested_run_id:
            return error_response(404, "Run not found.")
        if requested_run_id:
            user_id = int(payload["user_id"]) if payload.get("user_id") else None
            run_record = find_web_run_record(user_id, requested_run_id) if user_id else None
            if not run_record:
                return error_response(404, "Run not found.")
            run_dir, structured_path = require_run_file(
                run_record["run_dir"], "structured_output.json"
            )
        else:
            run_dir, structured_path = require_run_file(payload.get("run_dir"), "structured_output.json")
        require_run_dir_access(payload.get("user_id"), run_dir)
        if run_output_is_incomplete(run_dir):
            return error_response(404, "Document not found.")
        data = json.loads(structured_path.read_text(encoding="utf-8"))
        output_path = run_dir / "output.docx"
        check_path = run_dir / "docx_check.json"
        check = render_docx(data, output_path)
        check_path.write_text(json.dumps(check, ensure_ascii=False, indent=2), encoding="utf-8")
        status = "success" if check.get("status") != "FAIL" else "error"
        return json_response(
            {
                "status": status,
                "output_path": path_for_ui(output_path) if output_path.exists() else None,
                "check_path": path_for_ui(check_path),
                "check": check,
            },
            status=200 if status == "success" else 500,
        )
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        return error_response(400, str(exc))
    except Exception as exc:
        print(f"DOCX render failed: {exc}")
        return error_response(500, "DOCX render failed.")


def handle_fill_template(payload):
    requested_run_id = _web_run_id(payload.get("run_id"))
    if payload.get("run_id") and not requested_run_id:
        return error_response(404, "Run not found.")
    try:
        if requested_run_id:
            user_id = int(payload["user_id"]) if payload.get("user_id") else None
            run_record = find_web_run_record(user_id, requested_run_id) if user_id else None
            if not run_record:
                return error_response(404, "Run not found.")
            run_dir, structured_path = require_run_file(
                run_record["run_dir"], "structured_output.json"
            )
        else:
            run_dir, structured_path = require_run_file(
                payload.get("run_dir"), "structured_output.json"
            )
        require_run_dir_access(payload.get("user_id"), run_dir)
        if run_output_is_incomplete(run_dir):
            return error_response(404, "Document not found.")
        template_path = resolve_template_path(
            payload.get("template_path"),
            user_id=payload.get("user_id"),
            template_ref=payload.get("template_ref"),
        )

        output_path = run_dir / "filled_template.docx"
        report_path = run_dir / "template_fill_report.json"
        mapping_path = run_dir / "template_mapping.json"
        if payload.get("llm_map"):
            report = fill_docx_template_with_llm_mapping(
                template_path,
                structured_path,
                output_path,
                report_path,
                mapping_output_path=mapping_path,
            )
        else:
            report = fill_docx_template(template_path, structured_path, output_path, report_path)
        status = "success" if report.get("status") != "FAIL" else "error"
        return json_response(
            {
                "status": status,
                "run_id": run_dir.name,
                "output_path": path_for_ui(output_path) if output_path.exists() else None,
                "report_path": path_for_ui(report_path),
                "mapping_path": path_for_ui(mapping_path) if payload.get("llm_map") and mapping_path.exists() else None,
                "report": report,
            },
            status=200 if status == "success" else 500,
        )
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        return error_response(400, str(exc))
    except Exception as exc:
        print(f"Template fill failed: {exc}")
        return error_response(500, "Template fill failed.")


def summarize_template_slots(slots):
    fillable_slots = [
        slot
        for slot in slots
        if is_placeholder_text(slot.get("current_text", ""))
        or slot.get("slot_type") == "table_block_cell"
    ]
    prefilled_slots = [
        slot
        for slot in slots
        if not is_placeholder_text(slot.get("current_text", ""))
        and slot.get("slot_type") != "table_block_cell"
    ]
    return {
        "total_slots": len(slots),
        "fillable_slots": len(fillable_slots),
        "prefilled_slots": len(prefilled_slots),
        "slot_types": {
            slot_type: sum(1 for slot in slots if slot.get("slot_type") == slot_type)
            for slot_type in sorted({slot.get("slot_type", "unknown") for slot in slots})
        },
    }


def handle_inspect_template(payload):
    try:
        template_path = resolve_template_path(
            payload.get("template_path"),
            user_id=payload.get("user_id"),
            template_ref=payload.get("template_ref"),
        )
        slots = extract_template_slots(template_path, include_prefilled=True)
        return json_response(
            {
                "status": "success",
                "summary": summarize_template_slots(slots),
                "slots": slots,
            }
        )
    except (FileNotFoundError, PermissionError, ValueError, zipfile.BadZipFile):
        return error_response(400, "Template inspect failed.")
    except Exception as exc:
        print(f"Template inspect failed: {exc}")
        return error_response(500, "Template inspect failed.")


def handle_draft_template(payload):
    try:
        user_id = int(payload["user_id"]) if payload.get("user_id") else None
        raw_input = str(payload.get("raw_input") or "").strip()
        if not raw_input:
            return error_response(400, "Raw input is required.")
        resolved_case_id = None
        if payload.get("case_id") not in (None, ""):
            try:
                resolved_case_id = int(payload.get("case_id"))
            except (TypeError, ValueError):
                return error_response(400, "case_id must be an integer.")
            if user_id and not STORE.get_case(user_id, resolved_case_id):
                return error_response(404, "Case not found.")
        template_path = resolve_template_path(
            payload.get("template_path"),
            user_id=user_id,
            template_ref=payload.get("template_ref"),
        )

        requested_run_id = _web_run_id(payload.get("run_id"))
        existing_record = None
        if payload.get("run_id") and not requested_run_id:
            return error_response(404, "Run not found.")
        if requested_run_id:
            existing_record = (
                find_web_run_record(user_id, requested_run_id) if user_id else None
            )
            if not existing_record:
                return error_response(404, "Run not found.")
            run_dir = Path(existing_record["run_dir"]).resolve()
            require_run_dir_access(user_id, run_dir)
            existing_case_id = existing_record.get("case_id")
            if resolved_case_id is None:
                resolved_case_id = existing_case_id
            elif existing_case_id not in (None, resolved_case_id):
                return error_response(400, "case_id does not match the selected run.")
        else:
            run_dir = optional_run_dir(
                payload.get("run_dir"), workflow_id="TEMPLATE", user_id=user_id
            )
        output_path = run_dir / "filled_template.docx"
        draft_path = run_dir / "template_draft.json"
        report_path = run_dir / "template_fill_report.json"
        report = fill_docx_template_from_raw(
            template_path,
            raw_input,
            output_path,
            report_path,
            draft_path,
            style=str(payload.get("style") or "professional_concise"),
            custom_style=str(payload.get("custom_style") or ""),
            existing_content_policy=str(payload.get("existing_content_policy") or "merge"),
        )
        if user_id:
            STORE.register_run_artifact(
                user_id,
                path_for_ui(run_dir),
                workflow=(existing_record or {}).get("workflow") or "TEMPLATE",
                case_id=resolved_case_id,
                source_action=(existing_record or {}).get("source_action") or "template.draft",
            )
            STORE.audit(
                user_id,
                resolved_case_id,
                "template.draft",
                {"template_path": str(template_path), "run_dir": path_for_ui(run_dir)},
            )
            append_run_log(
                "template.draft",
                user_id=user_id,
                case_id=resolved_case_id,
                details={
                    "template_path": str(template_path),
                    "run_dir": path_for_ui(run_dir),
                    "status": report.get("status"),
                    "output_path": path_for_ui(output_path) if output_path.exists() else None,
                    "report_path": path_for_ui(report_path),
                },
            )
        status = "success" if report.get("status") != "FAIL" else "error"
        return json_response(
            {
                "status": status,
                "run_id": run_dir.name,
                "run_dir": path_for_ui(run_dir),
                "output_path": path_for_ui(output_path) if output_path.exists() else None,
                "draft_path": path_for_ui(draft_path) if draft_path.exists() else None,
                "report_path": path_for_ui(report_path),
                "report": report,
            },
            status=200 if status == "success" else 500,
        )
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        return error_response(400, str(exc))
    except Exception as exc:
        print(f"Template draft failed: {exc}")
        return error_response(500, "Template draft failed.")


def _json_response_payload(response):
    status, _headers, body = response
    try:
        payload = json.loads(body.decode("utf-8"))
    except (AttributeError, UnicodeDecodeError, json.JSONDecodeError):
        payload = None
    return status, payload


def _product_run_artifact(user, run_id, artifact_key):
    run_id = _web_run_id(run_id)
    record = find_web_run_record(user["id"], run_id) if run_id else None
    if not record:
        return None
    run_dir = Path(str(record.get("run_dir") or "")).resolve()
    target = run_artifact_path(run_dir, artifact_key, record=record)
    if target is None or not target.is_file():
        return None
    return {
        "run_id": run_id,
        "filename": target.name,
        "download_url": f"/api/runs/{quote(run_id, safe='')}/artifacts/{artifact_key}",
    }


def _safe_archive_name(value):
    normalized = str(value or "").replace("\\", "/").strip()
    if (
        not normalized
        or normalized.startswith("/")
        or re.match(r"^[A-Za-z]:/", normalized)
        or any(part in {"", ".", ".."} for part in normalized.split("/"))
    ):
        return None
    return normalized


def _safe_exported_at(value):
    if not isinstance(value, str):
        return ""
    value = value.strip()
    if not re.fullmatch(
        r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:Z|[+-]\d{2}:\d{2})",
        value,
    ):
        return ""
    return value


def _safe_export_manifest(manifest, artifact_key):
    if not isinstance(manifest, dict):
        return {}
    if artifact_key == "case_export":
        raw_artifacts = manifest.get("artifacts")
        raw_artifacts = raw_artifacts if isinstance(raw_artifacts, dict) else {}
        safe_artifacts = {
            key: raw_artifacts[key]
            for key in (
                "upload_count",
                "run_count",
                "audit_log_count",
                "recent_activity_count",
            )
            if isinstance(raw_artifacts.get(key), int)
            and not isinstance(raw_artifacts.get(key), bool)
        }
        included_files = raw_artifacts.get("included_files")
        if isinstance(included_files, list):
            safe_artifacts["included_files"] = [
                safe_name
                for item in included_files
                if (safe_name := _safe_archive_name(item))
            ]
        return {
            "exported_at": _safe_exported_at(manifest.get("exported_at")),
            "artifacts": safe_artifacts,
        }
    if artifact_key == "workspace_backup":
        counts = manifest.get("counts")
        counts = counts if isinstance(counts, dict) else {}
        safe_counts = {
            key: counts[key]
            for key in ("cases", "uploads", "audit_logs", "runs", "recent_activity")
            if isinstance(counts.get(key), int) and not isinstance(counts.get(key), bool)
        }
        return {
            "version": manifest.get("version") if isinstance(manifest.get("version"), int) else None,
            "exported_at": _safe_exported_at(manifest.get("exported_at")),
            "counts": safe_counts,
        }
    return {}


def _product_export_response(response, user, artifact_key):
    status, payload = _json_response_payload(response)
    if status >= 400 or not isinstance(payload, dict):
        return response
    run_id = payload.get("run_id") or Path(str(payload.get("run_dir") or "")).name
    artifact = _product_run_artifact(user, run_id, artifact_key)
    if not artifact:
        return error_response(500, "Export is unavailable.")
    return json_response(
        {
            "status": str(payload.get("status") or "success"),
            **artifact,
            "manifest": _safe_export_manifest(payload.get("manifest"), artifact_key),
        },
        status=status,
    )


def _product_upload_response(response):
    status, payload = _json_response_payload(response)
    if status >= 400 or not isinstance(payload, dict):
        return response
    safe = {"status": str(payload.get("status") or "success")}
    if isinstance(payload.get("upload"), dict):
        safe["upload"] = serialize_upload(payload["upload"])
    if isinstance(payload.get("uploads"), list):
        safe["uploads"] = [
            serialize_upload(item) for item in payload["uploads"] if isinstance(item, dict)
        ]
    if isinstance(payload.get("policy"), dict):
        safe["policy"] = payload["policy"]
    return json_response(safe, status=status)


def _product_document_artifact_response(
    response, user, artifact_key, failure_message, requested_run_id=None
):
    status, payload = _json_response_payload(response)
    if status >= 400 or not isinstance(payload, dict):
        return error_response(status, failure_message) if status >= 400 else response
    run_id = payload.get("run_id") or requested_run_id
    if not run_id and payload.get("output_path"):
        run_id = Path(str(payload["output_path"])).parent.name
    artifact = _product_run_artifact(user, run_id, artifact_key)
    if not artifact:
        return error_response(500, failure_message)
    return json_response({"status": str(payload.get("status") or "success"), **artifact}, status=status)


def handle_login(payload, handler=None):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    auth = STORE.authenticate(username, password)
    if not auth:
        return error_response(401, "Invalid username or password.")
    STORE.audit(auth["user"]["id"], None, "auth.login", {"username": username})
    append_run_log("auth.login", user_id=auth["user"]["id"], details={"username": username})
    return json_response_with_headers(
        {
            "status": "success",
            "user": auth["user"],
            "expires_at": auth["expires_at"],
            "auth_config": auth_config(),
            "workspace_policy": workspace_policy(),
            "deployment_readiness": deployment_readiness(),
            "model_attribution": configured_model_attribution(),
        },
        {"Set-Cookie": cookie_header(auth["token"], secure=request_is_https(handler))},
    )


def mobile_json_response(payload, status=200):
    return json_response_with_headers(
        {"api_version": MOBILE_API_VERSION, **payload},
        {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        status=status,
    )


def mobile_error_response(status, code, message):
    return mobile_json_response(
        {"status": "error", "code": code, "message": message},
        status=status,
    )


def handle_mobile_login(payload):
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    auth = STORE.authenticate(username, password)
    if not auth:
        return mobile_error_response(401, "invalid_credentials", "Invalid username or password.")
    STORE.audit(auth["user"]["id"], None, "auth.mobile_login", {"username": username})
    append_run_log("auth.mobile_login", user_id=auth["user"]["id"], details={"username": username})
    return mobile_json_response(
        {
            "status": "success",
            "access_token": auth["token"],
            "token_type": "Bearer",
            "expires_at": auth["expires_at"],
            "user": auth["user"],
            "workspace_policy": workspace_policy(),
        }
    )


def handle_mobile_session(handler):
    user = current_mobile_user(handler)
    if not user:
        return mobile_error_response(401, "authentication_required", "Authentication required.")
    return mobile_json_response(
        {
            "status": "success",
            "authenticated": True,
            "user": user,
            "workspace_policy": workspace_policy(),
        }
    )


def handle_mobile_logout(handler):
    token = bearer_token(handler)
    user = STORE.session_user(token)
    if user:
        STORE.audit(user["id"], None, "auth.mobile_logout", {})
        append_run_log("auth.mobile_logout", user_id=user["id"])
    if token:
        STORE.logout(token)
    return mobile_json_response({"status": "success"})


def handle_mobile_cases(user, payload=None):
    payload = payload or {}
    action = str(payload.get("action") or "list").strip().lower()
    if action == "list":
        return mobile_json_response({"status": "success", "cases": STORE.list_cases(user["id"])})
    if action == "create":
        title = str(payload.get("title") or "").strip()
        client_code = str(payload.get("client_code") or "").strip()
        if not title:
            return mobile_error_response(400, "title_required", "A de-identified case title is required.")
        case_record = STORE.create_case(user["id"], title, client_code=client_code, notes="")
        append_run_log(
            "case.mobile_create",
            user_id=user["id"],
            case_id=case_record["id"],
            details={"title": case_record["title"], "client_code": case_record["client_code"]},
        )
        return mobile_json_response({"status": "success", "case": case_record}, status=201)
    if action == "delete":
        try:
            case_id = int(payload.get("case_id") or 0)
            confirmed_case_id = int(payload.get("confirm_case_id") or 0)
        except (TypeError, ValueError):
            case_id = confirmed_case_id = 0
        if not case_id or confirmed_case_id != case_id:
            return mobile_error_response(400, "confirmation_required", "Case deletion confirmation does not match.")
        status, _headers, body = handle_cases(user, {"action": "delete", "case_id": case_id})
        result = json.loads(body.decode("utf-8"))
        if status >= 400:
            return mobile_error_response(status, "case_delete_failed", str(result.get("message") or "Case deletion failed."))
        return mobile_json_response(
            {
                "status": "success",
                "deleted_case_id": case_id,
                "cases": result.get("cases") or [],
            }
        )
    return mobile_error_response(400, "unsupported_action", "Unsupported case action.")


def handle_mobile_case_detail(user, case_id):
    case_record = STORE.get_case(user["id"], int(case_id))
    if not case_record:
        return mobile_error_response(404, "case_not_found", "Case not found.")
    run_records = STORE.list_run_artifacts(user["id"], case_id=int(case_id))
    recent_runs = []
    for record in run_records:
        run_dir = Path(record["run_dir"])
        recent_runs.append(
            {
                "run_id": run_dir.name,
                "workflow": str(record.get("workflow") or ""),
                "created_at": record.get("created_at"),
            }
        )
    return mobile_json_response(
        {
            "status": "success",
            "case": case_record,
            "recent_runs": recent_runs,
        }
    )


def mobile_case_id_from_path(path):
    prefix = f"{MOBILE_API_PREFIX}/cases/"
    if not path.startswith(prefix):
        return None
    raw_id = path[len(prefix):].strip("/")
    if not raw_id.isdigit():
        return None
    return int(raw_id)


def handle_mobile_run(user, payload):
    try:
        case_id = int(payload.get("case_id") or 0)
    except (TypeError, ValueError):
        case_id = 0
    if not case_id or not STORE.get_case(user["id"], case_id):
        return mobile_error_response(404, "case_not_found", "Select a case in this workspace before running the agent.")
    user_input = str(payload.get("input") or "").strip()
    if not user_input:
        return mobile_error_response(400, "input_required", "Counselor material is required.")

    run_payload = {
        "workflow": "AUTO",
        "input": user_input,
        "structured": True,
        "render_docx": bool(payload.get("render_docx", True)),
        "dry_run": False,
        "output_style": str(payload.get("output_style") or "default"),
        "custom_output_style": str(payload.get("custom_output_style") or ""),
        "user_id": user["id"],
        "case_id": case_id,
    }
    status, _headers, body = handle_api_run(run_payload)
    result = json.loads(body.decode("utf-8"))
    if status >= 400:
        return mobile_error_response(
            status,
            "agent_run_failed",
            str(result.get("message") or "Agent run failed."),
        )

    run_id = _web_run_id(result.get("run_id"))
    record = find_mobile_run_record(user["id"], run_id)
    if not record:
        return mobile_error_response(404, "run_not_found", "Run not found.")
    try:
        internal_result = load_saved_run_payload(record)
    except (FileNotFoundError, PermissionError, ValueError):
        return mobile_error_response(404, "run_not_found", "Run not found.")
    for key in ("detected_workflow", "route_status", "route_notice"):
        internal_result[key] = result.get(key)
    safe_payload = mobile_safe_run_payload(internal_result, case_id=case_id, run_id=run_id)
    return mobile_json_response(safe_payload)


def valid_mobile_run_id(run_id):
    return bool(re.fullmatch(r"[A-Za-z0-9._-]{1,160}", str(run_id or "")))


def find_mobile_run_record(user_id, run_id):
    if not valid_mobile_run_id(run_id):
        return None
    for record in STORE.list_run_artifacts(user_id, limit=None):
        if Path(record["run_dir"]).name == run_id:
            return record
    return None


def mobile_run_artifacts(run_dir):
    artifacts = []
    for key in ("docx", "filled_template"):
        filename = RUN_ARTIFACT_FILE_NAMES[key]
        path = run_dir / filename
        if path.is_file():
            artifacts.append(
                {
                    "key": key,
                    "name": filename,
                    "content_type": mimetypes.guess_type(filename)[0] or "application/octet-stream",
                    "download_path": f"{MOBILE_API_PREFIX}/runs/{run_dir.name}/artifacts/{key}",
                }
            )
    return artifacts


def mobile_safe_run_payload(result, case_id, run_id):
    run_dir = Path(str(result.get("run_dir") or ""))
    validation = run_validation_summary(result)
    return {
        **validation,
        "case_id": case_id,
        "run_id": run_id,
        "detected_workflow": result.get("detected_workflow"),
        "detected_workflow_label": workflow_label(result.get("detected_workflow") or result.get("workflow")),
        "route_status": result.get("route_status"),
        "route_notice": result.get("route_notice"),
        "clean_output": result.get("clean_output") or "",
        "structured_output": result.get("structured_output"),
        "structured_check": result.get("structured_check"),
        "safety_check": result.get("safety_check"),
        "issues": result.get("issues") or [],
        "artifacts": [] if validation["status"] == "error" else mobile_run_artifacts(run_dir),
    }


def handle_mobile_run_detail(user, run_id):
    record = find_mobile_run_record(user["id"], run_id)
    if not record:
        return mobile_error_response(404, "run_not_found", "Run not found.")
    try:
        require_run_dir_access(user["id"], Path(record["run_dir"]))
        result = load_saved_run_payload(record)
    except (FileNotFoundError, PermissionError, ValueError) as exc:
        return mobile_error_response(404, "run_not_found", str(exc))
    return mobile_json_response(
        mobile_safe_run_payload(
            result,
            case_id=record.get("case_id"),
            run_id=run_id,
        )
    )


def handle_mobile_artifact_download(user, run_id, artifact_key):
    record = find_mobile_run_record(user["id"], run_id)
    if not record:
        return mobile_error_response(404, "run_not_found", "Run not found.")
    if artifact_key not in {"docx", "filled_template"}:
        return mobile_error_response(404, "artifact_not_found", "Artifact not found.")
    run_dir = Path(record["run_dir"]).resolve()
    target = run_dir / RUN_ARTIFACT_FILE_NAMES[artifact_key]
    try:
        require_run_dir_access(user["id"], run_dir)
        if run_output_is_incomplete(run_dir):
            raise FileNotFoundError("Artifact not found.")
        if not target.is_file():
            raise FileNotFoundError(target)
    except (FileNotFoundError, PermissionError, ValueError):
        return mobile_error_response(404, "artifact_not_found", "Artifact not found.")
    return (
        200,
        {
            "Content-Type": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
            "Content-Disposition": safe_content_disposition(target.name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        target.read_bytes(),
    )


def mobile_run_route(path):
    prefix = f"{MOBILE_API_PREFIX}/runs/"
    if not path.startswith(prefix):
        return None
    parts = [part for part in path[len(prefix):].split("/") if part]
    if len(parts) == 1 and valid_mobile_run_id(parts[0]):
        return {"run_id": parts[0], "artifact_key": None}
    if len(parts) == 3 and parts[1] == "artifacts" and valid_mobile_run_id(parts[0]):
        return {"run_id": parts[0], "artifact_key": parts[2]}
    return None


def is_admin_user(user):
    return bool(user and str(user.get("role") or "").lower() == "admin")


def _admin_target_user(payload):
    username = str(payload.get("username") or "").strip()
    target_id = payload.get("target_user_id")
    if username:
        target = STORE.get_user_by_username(username)
    elif target_id not in (None, ""):
        try:
            target = STORE.get_user(int(target_id))
        except (TypeError, ValueError):
            target = None
    else:
        target = None
    if not target:
        raise ValueError("User not found.")
    return target


def _record_admin_action(actor, action, target_id=None, status="success"):
    details = {"status": status}
    if target_id is not None:
        details["target_user_id"] = int(target_id)
    STORE.audit(actor["id"], None, action, details)
    append_run_log(action, user_id=actor["id"], details=details)


def handle_admin_users(user, payload=None):
    if not is_admin_user(user):
        return error_response(403, "Administrator access is required.")
    payload = payload or {}
    action = str(payload.get("action") or "list").strip().lower()
    try:
        if action == "list":
            return json_response({"status": "success", "users": STORE.list_users()})
        if action == "create":
            created = STORE.create_user(
                str(payload.get("username") or ""),
                str(payload.get("password") or ""),
                role=str(payload.get("role") or "counselor"),
            )
            _record_admin_action(user, "admin.user.create", created["id"])
            return json_response({"status": "success", "user": created}, status=201)
        if action == "invite":
            invitation = STORE.create_invitation(
                user["id"],
                str(payload.get("username") or ""),
                role=str(payload.get("role") or "counselor"),
                expires_in_hours=payload.get("expires_in_hours", 72),
            )
            _record_admin_action(user, "admin.invite.create")
            return json_response({"status": "success", "invite": invitation}, status=201)
        if action == "issue_recovery":
            target = _admin_target_user(payload)
            recovery = STORE.issue_recovery_token(
                user["id"],
                target["id"],
                expires_in_hours=payload.get("expires_in_hours", 24),
            )
            _record_admin_action(user, "admin.recovery.issue", target["id"])
            return json_response({"status": "success", "recovery": recovery}, status=201)
        if action == "reset_password":
            target = _admin_target_user(payload)
            updated = STORE.reset_user_password(
                user["id"], target["id"], str(payload.get("new_password") or "")
            )
            _record_admin_action(user, "admin.password.reset", target["id"])
            return json_response({"status": "success", "user": updated})
        return error_response(400, "Unsupported admin user action.")
    except PermissionError:
        return error_response(403, "Administrator access is required.")
    except ValueError as exc:
        return error_response(400, str(exc))


def handle_recover(payload, handler=None):
    token = str(payload.get("recovery_token") or "").strip()
    new_password = str(payload.get("new_password") or "")
    password_confirm = str(payload.get("new_password_confirm") or "")
    if not token:
        return error_response(400, "recovery_token is required.")
    if new_password != password_confirm:
        return error_response(400, "New password confirmation does not match.")
    try:
        target = STORE.recover_password(token, new_password)
        if not target:
            return error_response(403, "Recovery token is invalid or expired.")
    except ValueError as exc:
        return error_response(400, str(exc))
    auth = STORE.authenticate(target["username"], new_password)
    if not auth:
        return error_response(500, "Password updated, but sign-in failed.")
    _record_admin_action(
        {"id": target["user_id"]},
        "auth.recovery.complete",
        target["user_id"],
    )
    return json_response_with_headers(
        {
            "status": "success",
            "user": auth["user"],
            "expires_at": auth["expires_at"],
            "auth_config": auth_config(),
            "workspace_policy": workspace_policy(),
            "model_attribution": configured_model_attribution(),
        },
        {"Set-Cookie": cookie_header(auth["token"], secure=request_is_https(handler))},
    )


def continuation_rate_limit_seconds():
    return env_int("WORKBENCH_CONTINUATION_MIN_INTERVAL_MS", default=1000, minimum=0) / 1000.0


def continuation_max_chars():
    return env_int("WORKBENCH_CONTINUATION_MAX_CHARS", default=4000, minimum=1)


def handle_continuation(user, payload=None):
    payload = payload or {}
    request_id = str(payload.get("request_id") or "").strip()
    if not request_id or len(request_id) > 128:
        return error_response(400, "request_id is required.")
    if payload.get("enabled") is False:
        return error_response(400, "Continuation is disabled.")
    prefix = str(payload.get("prefix") or "")
    context = str(payload.get("context") or "")
    if not prefix.strip() and not context.strip():
        return error_response(400, "Continuation input is required.")
    if len(prefix) + len(context) > continuation_max_chars():
        return error_response(400, "Continuation input is too long.")

    case_id = payload.get("case_id")
    resolved_case_id = None
    if case_id not in (None, ""):
        try:
            resolved_case_id = int(case_id)
        except (TypeError, ValueError):
            return error_response(400, "case_id must be an integer.")
        if not STORE.get_case(user["id"], resolved_case_id):
            return error_response(404, "Case not found.")

    now = time.monotonic()
    interval = continuation_rate_limit_seconds()
    with _CONTINUATION_LOCK:
        previous = _CONTINUATION_LAST_REQUEST.get(user["id"])
        if previous is not None and interval and now - previous < interval:
            retry_after = max(1, int(interval - (now - previous) + 0.999))
            status, headers, body = error_response(429, "Continuation is temporarily rate limited.")
            headers["Retry-After"] = str(retry_after)
            return status, headers, body
        _CONTINUATION_LAST_REQUEST[user["id"]] = now

    try:
        result = run_continuation(prefix, context=context)
    except AgentInputError:
        return error_response(400, "Continuation input is invalid.")
    except Exception as exc:
        message = str(exc).lower()
        if "timeout" in message or "timed out" in message:
            return error_response(504, "Continuation timed out; try again.")
        if "deepseek_api_key" in message or "missing deepseek" in message:
            return error_response(503, "Continuation service unavailable.")
        return error_response(502, "Continuation failed; try again.")

    completion = str((result or {}).get("completion") or "").strip()
    if not completion:
        return error_response(502, "Continuation failed; try again.")
    return json_response({"status": "success", "request_id": request_id, "completion": completion})


def _document_run_id(value):
    run_id = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", run_id):
        return ""
    return run_id


def _authorized_document_run(user, run_id):
    run_id = _document_run_id(run_id)
    if not run_id:
        return None, None
    for record in STORE.list_run_artifacts(user["id"], limit=None):
        run_dir = Path(str(record.get("run_dir") or "")).resolve()
        if run_dir.name != run_id or not is_relative_to(run_dir, RUN_ROOT):
            continue
        if not run_dir.is_dir():
            return None, None
        return record, run_dir
    return None, None


def _document_view(document, run_id, record, run_dir):
    view = dict(document)
    view["run_id"] = run_id
    if record.get("case_id") is not None:
        view["case_id"] = record["case_id"]
    docx_available = (Path(run_dir) / RUN_ARTIFACT_FILE_NAMES["docx"]).is_file()
    view["docx_available"] = docx_available
    view["download_url"] = (
        f"/api/documents/download?run_id={quote(run_id, safe='')}" if docx_available else None
    )
    return view


def _document_revision_response(module, exc, run_id, record, run_dir):
    current = getattr(exc, "current", None)
    document = (
        _document_view(current, run_id, record, run_dir)
        if isinstance(current, dict)
        else None
    )
    return contract_error_response(
        409,
        "document_revision_conflict",
        "Document changed; reload before saving.",
        document=document,
    )


def _is_document_revision_conflict(module, exc):
    conflict_type = getattr(module, "DocumentRevisionConflict", None)
    return bool(conflict_type and isinstance(exc, conflict_type))


def _document_expected_revision(payload):
    raw_revision = payload.get("revision", payload.get("expected_revision"))
    if raw_revision in (None, ""):
        return None, None
    if isinstance(raw_revision, bool):
        return None, contract_error_response(400, "document_revision_invalid", "revision must be a non-negative integer.")
    try:
        revision = int(raw_revision)
    except (TypeError, ValueError):
        return None, contract_error_response(400, "document_revision_invalid", "revision must be a non-negative integer.")
    if revision < 0:
        return None, contract_error_response(400, "document_revision_invalid", "revision must be a non-negative integer.")
    return revision, None


def _document_candidate(payload, run_id):
    candidate = payload.get("document")
    if not isinstance(candidate, dict):
        return None, contract_error_response(400, "document_invalid", "document must be a canonical document object.")
    if candidate.get("document_id") != run_id:
        return None, contract_error_response(400, "document_invalid", "document_id must match run_id.")
    return dict(candidate), None


def _document_render_payload(result, run_dir, revision):
    status = str((result or {}).get("status") or "FAIL").upper()
    try:
        rendered_revision = int((result or {}).get("revision", revision))
    except (TypeError, ValueError):
        rendered_revision = revision
    if status == "PASS":
        return {
            "status": "PASS",
            "revision": rendered_revision,
            "docx_available": (Path(run_dir) / RUN_ARTIFACT_FILE_NAMES["docx"]).is_file(),
        }
    return {
        "status": "FAIL",
        "revision": rendered_revision,
        "message": "Document rendering failed; current text was kept.",
    }


def legacy_text_to_document_blocks(text):
    """Convert trusted legacy clean text into B's small canonical block vocabulary."""
    blocks = []
    paragraph_lines = []
    list_items = []
    list_ordered = False

    def flush_paragraph():
        if paragraph_lines:
            blocks.append(
                {
                    "type": "paragraph",
                    "runs": [{"text": "\n".join(paragraph_lines), "marks": []}],
                }
            )
            paragraph_lines.clear()

    def flush_list():
        if list_items:
            blocks.append(
                {
                    "type": "list",
                    "ordered": list_ordered,
                    "items": [[{"text": item, "marks": []}] for item in list_items],
                }
            )
            list_items.clear()

    for raw_line in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = raw_line.rstrip()
        if not line.strip():
            flush_paragraph()
            flush_list()
            continue
        heading = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading:
            flush_paragraph()
            flush_list()
            blocks.append(
                {
                    "type": "heading",
                    "level": len(heading.group(1)),
                    "runs": [{"text": heading.group(2).strip(), "marks": []}],
                }
            )
            continue
        unordered = re.match(r"^\s*[-*+]\s+(.+)$", line)
        ordered = re.match(r"^\s*\d+[.)]\s+(.+)$", line)
        if unordered or ordered:
            flush_paragraph()
            next_ordered = bool(ordered)
            if list_items and list_ordered != next_ordered:
                flush_list()
            list_ordered = next_ordered
            list_items.append((ordered or unordered).group(1).strip())
            continue
        flush_list()
        paragraph_lines.append(line)
    flush_paragraph()
    flush_list()
    return blocks


def load_or_initialize_current_document(module, run_dir, run_id):
    if run_output_is_incomplete(run_dir):
        return None
    current = module.load_current_document(run_dir)
    if isinstance(current, dict):
        return current
    source_path = Path(run_dir) / "clean_output.md"
    if not source_path.is_file():
        return None
    source_text = source_path.read_text(encoding="utf-8")
    if not source_text.strip():
        return None
    candidate = module.new_document(
        run_id,
        legacy_text_to_document_blocks(source_text),
    )
    try:
        return module.save_current_document(
            run_dir,
            candidate,
            expected_revision=0,
        )
    except Exception as exc:
        if _is_document_revision_conflict(module, exc):
            return module.load_current_document(run_dir)
        raise


def _document_run_still_authorized(user, run_dir):
    return bool(
        Path(run_dir).is_dir()
        and is_relative_to(run_dir, RUN_ROOT)
        and STORE.get_run_artifact(user["id"], str(run_dir))
    )


def initialize_current_document_for_registered_run(user_id, run_dir):
    module = get_document_module()
    if module is None:
        return None
    run_dir = Path(run_dir).resolve()
    with locked_document_run(run_dir):
        if not run_dir.is_dir() or not is_relative_to(run_dir, RUN_ROOT):
            return None
        if not STORE.get_run_artifact(int(user_id), str(run_dir)):
            return None
        return load_or_initialize_current_document(module, run_dir, run_dir.name)


def handle_document_get(user, run_id):
    normalized_run_id = _document_run_id(run_id)
    if not normalized_run_id:
        return contract_error_response(400, "document_run_required", "run_id is required.")
    module = get_document_module()
    if module is None:
        return contract_error_response(503, "document_service_unavailable", "Document service unavailable.")
    record, run_dir = _authorized_document_run(user, normalized_run_id)
    if not record:
        return contract_error_response(404, "document_not_found", "Document not found.")
    try:
        with locked_document_run(run_dir):
            if not _document_run_still_authorized(user, run_dir):
                return contract_error_response(404, "document_not_found", "Document not found.")
            document = load_or_initialize_current_document(
                module, run_dir, normalized_run_id
            )
            if not isinstance(document, dict):
                return contract_error_response(404, "document_not_found", "Document not found.")
            return json_response(
                {
                    "status": "success",
                    "document": _document_view(document, normalized_run_id, record, run_dir),
                }
            )
    except (ValueError, TypeError, json.JSONDecodeError):
        return contract_error_response(400, "document_invalid", "Stored document is invalid.")
    except (FileNotFoundError, OSError):
        return contract_error_response(404, "document_not_found", "Document not found.")


def handle_documents(user, payload=None, _lock_held=False):
    payload = payload or {}
    run_id = _document_run_id(payload.get("run_id"))
    if not run_id:
        return contract_error_response(400, "document_run_required", "run_id is required.")
    action = str(payload.get("action") or "").strip().lower()
    if action not in {"save", "regenerate"}:
        return contract_error_response(400, "document_action_invalid", "Unsupported document action.")
    module = get_document_module()
    if module is None:
        return contract_error_response(503, "document_service_unavailable", "Document service unavailable.")
    record, run_dir = _authorized_document_run(user, run_id)
    if not record:
        return contract_error_response(404, "document_not_found", "Document not found.")
    if not _lock_held:
        with locked_document_run(run_dir):
            if not _document_run_still_authorized(user, run_dir):
                return contract_error_response(404, "document_not_found", "Document not found.")
            return handle_documents(user, payload, _lock_held=True)
    if not _document_run_still_authorized(user, run_dir):
        return contract_error_response(404, "document_not_found", "Document not found.")
    if run_output_is_incomplete(run_dir):
        return contract_error_response(404, "document_not_found", "Document not found.")
    expected_revision, revision_error = _document_expected_revision(payload)
    if revision_error:
        return revision_error

    if action == "save":
        candidate, candidate_error = _document_candidate(payload, run_id)
        if candidate_error:
            return candidate_error
        try:
            saved = module.save_current_document(
                run_dir,
                candidate,
                expected_revision=expected_revision,
            )
        except Exception as exc:
            if _is_document_revision_conflict(module, exc):
                return _document_revision_response(module, exc, run_id, record, run_dir)
            if isinstance(exc, (ValueError, TypeError, KeyError, json.JSONDecodeError)):
                return contract_error_response(400, "document_invalid", "Document payload is invalid.")
            return contract_error_response(502, "document_save_failed", "Document could not be saved.")
        if not isinstance(saved, dict):
            return contract_error_response(502, "document_save_failed", "Document could not be saved.")
        return json_response(
            {
                "status": "success",
                "document": _document_view(saved, run_id, record, run_dir),
            }
        )

    if action == "regenerate":
        if payload.get("confirm_overwrite") is not True:
            return contract_error_response(
                409,
                "document_overwrite_confirmation_required",
                "Confirm overwrite before regenerating the Word document.",
            )
        try:
            current = module.load_current_document(run_dir)
        except (ValueError, TypeError, json.JSONDecodeError):
            return contract_error_response(400, "document_invalid", "Stored document is invalid.")
        except (FileNotFoundError, OSError):
            current = None
        if not isinstance(current, dict):
            return contract_error_response(404, "document_not_found", "Document not found.")
        if expected_revision is not None and expected_revision != current.get("revision"):
            class _CurrentRevisionConflict:
                pass

            conflict = _CurrentRevisionConflict()
            conflict.current = current
            return _document_revision_response(module, conflict, run_id, record, run_dir)

        candidate = payload.get("document")
        if candidate is not None:
            candidate, candidate_error = _document_candidate(payload, run_id)
            if candidate_error:
                return candidate_error
            try:
                current = module.save_current_document(
                    run_dir,
                    candidate,
                    expected_revision=expected_revision,
                )
            except Exception as exc:
                if _is_document_revision_conflict(module, exc):
                    return _document_revision_response(module, exc, run_id, record, run_dir)
                if isinstance(exc, (ValueError, TypeError, KeyError, json.JSONDecodeError)):
                    return contract_error_response(400, "document_invalid", "Document payload is invalid.")
                return contract_error_response(502, "document_save_failed", "Document could not be saved.")
        revision = current.get("revision", 0)
        template_path = None
        template_ref = current.get("template_ref") if isinstance(current, dict) else None
        if template_ref:
            try:
                template_path = resolve_template_path(
                    user_id=user["id"], template_ref=template_ref
                )
            except (FileNotFoundError, PermissionError, ValueError):
                return json_response(
                    {
                        "status": "success",
                        "document": _document_view(current, run_id, record, run_dir),
                        "render": {
                            "status": "FAIL",
                            "revision": revision,
                            "message": "Document rendering failed; current text was kept.",
                        },
                    }
                )
        try:
            rendered = module.render_current_document(
                run_dir,
                template_path=template_path,
            )
        except Exception:
            rendered = {"status": "FAIL", "revision": revision}
        return json_response(
            {
                "status": "success",
                "document": _document_view(current, run_id, record, run_dir),
                "render": _document_render_payload(rendered, run_dir, revision),
            }
        )

    return contract_error_response(400, "document_action_invalid", "Unsupported document action.")


def handle_document_download(user, run_id):
    normalized_run_id = _document_run_id(run_id)
    if not normalized_run_id:
        return contract_error_response(400, "document_run_required", "run_id is required.")
    module = get_document_module()
    if module is None:
        return contract_error_response(503, "document_service_unavailable", "Document service unavailable.")
    record, run_dir = _authorized_document_run(user, normalized_run_id)
    if not record:
        return contract_error_response(404, "document_not_found", "Document not found.")
    with locked_document_run(run_dir):
        if not _document_run_still_authorized(user, run_dir):
            return contract_error_response(404, "document_not_found", "Document not found.")
        if run_output_is_incomplete(run_dir):
            return contract_error_response(404, "document_not_found", "Document not found.")
        try:
            document = module.load_current_document(run_dir)
        except (ValueError, TypeError, json.JSONDecodeError):
            return contract_error_response(400, "document_invalid", "Stored document is invalid.")
        except (FileNotFoundError, OSError):
            return contract_error_response(404, "document_not_found", "Document not found.")
        if not isinstance(document, dict):
            return contract_error_response(404, "document_not_found", "Document not found.")
        target = (run_dir / RUN_ARTIFACT_FILE_NAMES["docx"]).resolve()
        if not target.is_file() or not is_relative_to(target, RUN_ROOT):
            return contract_error_response(404, "document_not_found", "Document not found.")
        return (
            200,
            {
                "Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                "Content-Disposition": safe_content_disposition(f"{normalized_run_id}-document.docx"),
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
            },
            target.read_bytes(),
        )


USAGE_EXPORT_FIELDS = [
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
]


def _read_metadata(path):
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, json.JSONDecodeError):
        return {}
    return value if isinstance(value, dict) else {}


def _usage_export_record(record):
    run_dir = Path(str(record.get("run_dir") or "")).resolve()
    metadata = _read_metadata(run_dir / "metadata.json")
    normalized = metadata.get("usage_normalized")
    if not isinstance(normalized, dict):
        normalized = normalize_usage(metadata.get("usage"))

    def safe_int(value):
        return value if isinstance(value, int) and not isinstance(value, bool) and value >= 0 else None

    input_tokens = safe_int(normalized.get("input_tokens"))
    output_tokens = safe_int(normalized.get("output_tokens"))
    total_tokens = safe_int(normalized.get("total_tokens"))
    usage_status = "available" if input_tokens is not None and output_tokens is not None and total_tokens is not None else "unavailable"
    latency = metadata.get("latency_seconds")
    if not isinstance(latency, (int, float)) or isinstance(latency, bool) or latency < 0:
        latency = None
    return {
        "run_id": run_dir.name,
        "timestamp": record.get("created_at") or metadata.get("created_at"),
        "provider": str(metadata.get("provider") or ""),
        "model": str(metadata.get("model") or ""),
        "workflow": str(record.get("workflow") or metadata.get("workflow") or ""),
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "total_tokens": total_tokens,
        "usage_status": usage_status,
        "status": str(metadata.get("status") or "unknown"),
        "latency_seconds": latency,
    }


def build_case_usage_payload(user, case_id):
    if not is_admin_user(user):
        return None, error_response(403, "Administrator access is required.")
    try:
        resolved_case_id = int(case_id)
    except (TypeError, ValueError):
        return None, error_response(400, "case_id must be an integer.")
    case_record = STORE.get_case(user["id"], resolved_case_id)
    if not case_record:
        return None, error_response(404, "Case not found.")
    records = []
    for record in STORE.list_run_artifacts(
        user["id"], case_id=resolved_case_id, limit=None
    ):
        run_dir = Path(str(record.get("run_dir") or "")).resolve()
        if not run_dir.is_dir() or not is_relative_to(run_dir, RUN_ROOT):
            continue
        records.append(_usage_export_record(record))
    totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "total_tokens": 0,
        "run_count": len(records),
    }
    for record in records:
        if record["usage_status"] != "available":
            continue
        totals["input_tokens"] += record["input_tokens"]
        totals["output_tokens"] += record["output_tokens"]
        totals["total_tokens"] += record["total_tokens"]
    return {
        "status": "success",
        "scope": "single_case",
        "case_id": resolved_case_id,
        "records": records,
        "totals": totals,
    }, None


def handle_case_usage(user, case_id):
    payload, error = build_case_usage_payload(user, case_id)
    return error or json_response(payload)


def handle_case_usage_export(user, case_id, export_format):
    export_format = str(export_format or "").strip().lower()
    if export_format not in {"json", "csv"}:
        return error_response(400, "format must be json or csv.")
    payload, error = build_case_usage_payload(user, case_id)
    if error:
        return error
    if export_format == "json":
        return json_response({**payload, "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})

    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=USAGE_EXPORT_FIELDS, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(payload["records"])
    case_number = payload["case_id"]
    return (
        200,
        {
            "Content-Type": "text/csv; charset=utf-8",
            "Content-Disposition": safe_content_disposition(f"case-{case_number}-usage.csv"),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        stream.getvalue().encode("utf-8"),
    )


def handle_signup(payload, handler=None):
    config = auth_config()
    username = str(payload.get("username") or "").strip()
    password = str(payload.get("password") or "")
    password_confirm = str(payload.get("password_confirm") or "")
    if password != password_confirm:
        return error_response(400, "Password confirmation does not match.")
    invite_code = str(os.environ.get("WORKBENCH_SIGNUP_INVITE_CODE", "")).strip()
    provided_invite = str(payload.get("invite_code") or "").strip()
    invite_token = str(payload.get("invite_token") or "").strip()
    invitation = None
    created_user = None
    if invite_token:
        try:
            created_user = STORE.accept_invitation(invite_token, username, password)
        except ValueError as exc:
            return error_response(400, str(exc))
        if not created_user:
            return error_response(403, "Invite is invalid or expired.")
    elif not config["signup_enabled"]:
        return error_response(403, "Account creation is disabled for this deployment.")
    elif invite_code and provided_invite != invite_code:
        return error_response(403, "Invite code is invalid.")

    if created_user is None:
        try:
            created_user = STORE.create_user(username, password, role="counselor")
        except ValueError as exc:
            return error_response(400, str(exc))

    auth = STORE.authenticate(created_user["username"], password)
    if not auth:
        return error_response(500, "Account created, but sign-in failed.")

    STORE.audit(auth["user"]["id"], None, "auth.signup", {"username": created_user["username"]})
    append_run_log("auth.signup", user_id=auth["user"]["id"], details={"username": created_user["username"]})
    return json_response_with_headers(
        {
            "status": "success",
            "user": auth["user"],
            "expires_at": auth["expires_at"],
            "auth_config": config,
            "workspace_policy": workspace_policy(),
            "deployment_readiness": deployment_readiness(),
            "model_attribution": configured_model_attribution(),
        },
        {"Set-Cookie": cookie_header(auth["token"], secure=request_is_https(handler))},
    )


def handle_logout(handler):
    token = cookie_token(handler)
    user = STORE.session_user(token)
    if user:
        STORE.audit(user["id"], None, "auth.logout", {})
        append_run_log("auth.logout", user_id=user["id"])
    STORE.logout(token)
    return json_response_with_headers(
        {"status": "success"},
        {"Set-Cookie": clear_cookie_header(secure=request_is_https(handler))},
    )


def handle_session(handler):
    user = current_user(handler)
    return json_response(
        {
            "status": "success",
            "user": user,
            "authenticated": bool(user),
            "auth_config": auth_config(),
            "workspace_policy": workspace_policy(),
            "deployment_readiness": deployment_readiness(),
            "model_attribution": configured_model_attribution(),
        }
    )


def handle_account(user, payload):
    action = str(payload.get("action") or "").strip().lower()
    if action != "change_password":
        return error_response(400, "Unsupported account action.")

    current_password = str(payload.get("current_password") or "")
    new_password = str(payload.get("new_password") or "")
    new_password_confirm = str(payload.get("new_password_confirm") or "")
    if new_password != new_password_confirm:
        return error_response(400, "New password confirmation does not match.")

    try:
        updated_user = STORE.update_user_password(user["id"], current_password, new_password)
    except ValueError as exc:
        return error_response(400, str(exc))

    STORE.audit(user["id"], None, "auth.password_change", {"username": user["username"]})
    append_run_log("auth.password_change", user_id=user["id"], details={"username": user["username"]})
    return json_response(
        {
            "status": "success",
            "message": "Password updated. Use the new password for future sign-ins.",
            "user": updated_user,
        }
    )


def list_recent_runs(user_id, case_id=None, limit=12):
    if not RUN_LOG_PATH.exists():
        return []

    entries = []
    for line in RUN_LOG_PATH.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            continue
        if entry.get("user_id") != user_id:
            continue
        if case_id is not None and entry.get("case_id") != case_id:
            continue
        if entry.get("action") not in {"workflow.run", "template.draft", "file.upload", "case.create", "case.update", "case.export"}:
            continue
        entries.append(entry)

    entries.sort(key=lambda item: item.get("timestamp", ""), reverse=True)
    return entries[:limit]


def _activity_run_id(details):
    if not isinstance(details, dict):
        return ""
    for key, is_file in (("run_dir", False), ("output_path", True)):
        value = str(details.get(key) or "").strip().replace("\\", "/").rstrip("/")
        if not value:
            continue
        parts = [part for part in value.split("/") if part]
        if is_file and parts:
            parts.pop()
        if parts:
            return _web_run_id(parts[-1])
    return ""


def product_recent_activity(user_id, entries):
    """Return case activity without local paths, routing diagnostics, or raw logs."""
    safe_entries = []
    for entry in entries or []:
        details = entry.get("details") if isinstance(entry, dict) else {}
        details = details if isinstance(details, dict) else {}
        safe_details = product_audit_detail(details)
        run_id = _activity_run_id(details)
        record = find_web_run_record(user_id, run_id) if run_id else None
        if record:
            summary = summarize_run_artifact(record)
            safe_details.update(
                {
                    "run_id": summary["run_id"],
                    "available_files": summary["available_files"],
                    "download_files": summary["download_files"],
                    **{key: summary[key] for key in ("status", "validation", "error_code", "retryable", "message") if key in summary},
                }
            )
        safe_entries.append(
            {
                "timestamp": entry.get("timestamp"),
                "action": entry.get("action"),
                "case_id": entry.get("case_id"),
                "details": safe_details,
            }
        )
    return safe_entries


def parse_audit_log_entry(entry):
    parsed = dict(entry)
    details = parsed.get("details")
    if isinstance(details, str):
        try:
            parsed["details"] = json.loads(details)
        except json.JSONDecodeError:
            pass
    return parsed


PRODUCT_AUDIT_DETAIL_SCALARS = frozenset(
    {
        "workflow",
        "requested_workflow",
        "status",
        "title",
        "client_code",
        "original_name",
        "name",
        "size_bytes",
        "content_type",
        "file_count",
        "username",
        "target_user_id",
        "deleted_case_id",
        "retention_days",
        "cutoff",
        "exported_at",
        "structured",
        "render_docx",
        "dry_run",
    }
)
PRODUCT_AUDIT_COUNT_FIELDS = frozenset(
    {"cases", "uploads", "run_artifacts", "audit_logs", "runs", "recent_activity"}
)


def product_audit_detail(details):
    """Return only user-facing audit facts, never raw paths or diagnostics."""
    if not isinstance(details, dict):
        return {}
    safe_details = {}
    for key in PRODUCT_AUDIT_DETAIL_SCALARS:
        if key not in details:
            continue
        value = details[key]
        if isinstance(value, (str, int, float, bool)) or value is None:
            safe_details[key] = value
    counts = details.get("counts")
    if isinstance(counts, dict):
        safe_counts = {
            key: counts[key]
            for key in PRODUCT_AUDIT_COUNT_FIELDS
            if isinstance(counts.get(key), int) and not isinstance(counts.get(key), bool)
        }
        if safe_counts:
            safe_details["counts"] = safe_counts
    return safe_details


def product_audit_log_entry(entry):
    parsed = parse_audit_log_entry(entry)
    return {
        "id": parsed.get("id"),
        "case_id": parsed.get("case_id"),
        "action": parsed.get("action"),
        "details": product_audit_detail(parsed.get("details")),
        "created_at": parsed.get("created_at"),
    }


def product_audit_logs(user_id, case_id=None, limit=50):
    return [
        product_audit_log_entry(entry)
        for entry in STORE.list_audit_logs(user_id, limit=limit, case_id=case_id)
    ]


def case_export_file_name(case_record):
    return f"case-{int(case_record['id'])}-package.zip"


PORTABLE_FILENAME_FORBIDDEN = frozenset('<>:"/\\|?*')
WINDOWS_RESERVED_FILENAME_STEMS = frozenset(
    {"CON", "PRN", "AUX", "NUL"}
    | {f"COM{index}" for index in range(1, 10)}
    | {f"LPT{index}" for index in range(1, 10)}
)


def _is_windows_reserved_filename(value):
    stem = value.split(".", 1)[0].rstrip(" .").upper()
    return stem in WINDOWS_RESERVED_FILENAME_STEMS


def portable_filename_component(value, *, sanitize=False, kind="file"):
    """Return one portable filename component or reject an unsafe archive name."""
    if not isinstance(value, str):
        if not sanitize:
            raise ValueError(f"Unsafe {kind} file name in workspace backup.")
        raw_name = str(value or "")
    else:
        raw_name = value
    if sanitize:
        candidate = raw_name.replace("\\", "/").rsplit("/", 1)[-1]
        candidate = "".join(
            "_"
            if ord(char) < 32 or ord(char) == 127 or char in PORTABLE_FILENAME_FORBIDDEN
            else char
            for char in candidate
        ).strip(" .")
        if not candidate:
            candidate = "upload.bin"
        if _is_windows_reserved_filename(candidate):
            candidate = f"_{candidate}"
        return candidate

    candidate = raw_name
    if (
        not candidate
        or candidate != candidate.strip()
        or any(ord(char) < 32 or ord(char) == 127 for char in candidate)
        or any(char in PORTABLE_FILENAME_FORBIDDEN for char in candidate)
        or candidate.endswith((".", " "))
        or _is_windows_reserved_filename(candidate)
    ):
        raise ValueError(f"Unsafe {kind} file name in workspace backup.")
    return candidate


def canonical_workspace_archive_path(value):
    """Validate one exact, portable ZIP member path without normalizing it."""
    if not isinstance(value, str) or not value or value != value.strip():
        raise ValueError("Workspace backup upload archive_path is invalid.")
    if "\\" in value or value.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", value):
        raise ValueError("Workspace backup upload archive_path is invalid.")
    parts = value.split("/")
    if any(not part or part in {".", ".."} for part in parts):
        raise ValueError("Workspace backup upload archive_path is invalid.")
    try:
        for part in parts:
            portable_filename_component(part, kind="archive")
    except ValueError as exc:
        raise ValueError("Workspace backup upload archive_path is invalid.") from exc
    return value


def validated_upload_display_name(name):
    """Return (legacy-safe component, generated-safe component) for an upload display name."""
    if (
        not isinstance(name, str)
        or not name
        or name != name.strip()
        or "/" in name
        or "\\" in name
        or any(ord(char) < 32 or ord(char) == 127 for char in name)
        or name.endswith((".", " "))
    ):
        raise ValueError("Unsafe upload file name in workspace backup.")
    safe_name = portable_filename_component(name, sanitize=True, kind="upload")
    try:
        legacy_name = portable_filename_component(name, kind="upload")
    except ValueError:
        legacy_name = None
    return legacy_name, safe_name


def workspace_upload_archive_name(upload):
    """Build a unique, path-safe ZIP member name for one uploaded file."""
    upload_id = int(upload["id"])
    safe_name = portable_filename_component(
        upload.get("original_name"), sanitize=True, kind="upload"
    )
    return f"uploads/{upload_id}-{safe_name}"


def add_file_to_zip(archive, source_path, archive_path):
    source = Path(source_path)
    if source.is_file():
        archive.write(source, archive_path)
        return True
    return False


def store_lifecycle_operation(function):
    @wraps(function)
    def wrapped(*args, **kwargs):
        with STORE.lifecycle_lock:
            return function(*args, **kwargs)
    return wrapped


@store_lifecycle_operation
def build_case_export_bundle(user, case_record):
    uploads = STORE.list_uploads(user["id"], case_id=case_record["id"])
    audit_logs = [parse_audit_log_entry(item) for item in STORE.list_audit_logs(user["id"], limit=None, case_id=case_record["id"])]
    recent_runs = list_recent_runs(user["id"], case_id=case_record["id"], limit=None)
    run_artifacts = STORE.list_run_artifacts(user["id"], case_id=case_record["id"], limit=None)

    export_dir = create_run_dir(run_root=RUN_ROOT, workflow_id=f"CASE-EXPORT-{case_record['id']}")
    export_dir = Path(export_dir).resolve()
    bundle_path = (export_dir / case_export_file_name(case_record)).resolve()
    if not is_relative_to(bundle_path, export_dir):
        raise PermissionError("Case export path is outside the approved run directory.")
    manifest = {
        "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "case": case_record,
        "artifacts": {
            "upload_count": len(uploads),
            "run_count": len(run_artifacts),
            "audit_log_count": len(audit_logs),
            "recent_activity_count": len(recent_runs),
        },
    }
    included_files = []

    with zipfile.ZipFile(bundle_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("case-summary.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        archive.writestr("audit-log.json", json.dumps(audit_logs, ensure_ascii=False, indent=2))
        archive.writestr("recent-runs.json", json.dumps(recent_runs, ensure_ascii=False, indent=2))

        exported_uploads = []
        for upload in uploads:
            source = Path(upload["stored_path"])
            archive_name = (workspace_upload_archive_name(upload) if upload.get("purpose") in {"ocr_source", "document_source"}
                            else f"uploads/{Path(upload['original_name']).name}")
            if add_file_to_zip(archive, source, archive_name):
                included_files.append(archive_name)
                exported_uploads.append({**serialize_upload(upload), "confirmed_text": upload.get("confirmed_text"),
                                         "source_manifest": json.loads(upload["source_manifest"]) if upload.get("source_manifest") else None,
                                         "archive_path": archive_name})
        archive.writestr("uploads.json", json.dumps(exported_uploads, ensure_ascii=False, indent=2))

        artifact_names = [
            "input.json",
            "prompt_package.txt",
            "metadata.json",
            "raw_output.txt",
            "clean_output.md",
            "structured_output.json",
            "structured_check.json",
            "safety_check.json",
            "output.docx",
            "docx_check.json",
            CURRENT_DOCUMENT_FILENAME,
            "filled_template.docx",
            "template_draft.json",
            "template_fill_report.json",
        ]
        for run_record in run_artifacts:
            run_dir = Path(run_record["run_dir"])
            if not is_relative_to(run_dir, RUN_ROOT):
                continue
            with locked_document_run(run_dir):
                if not run_dir.is_dir() or not STORE.get_run_artifact(
                    user["id"], str(run_dir)
                ):
                    continue
                for artifact_name in artifact_names:
                    source = run_dir / artifact_name
                    archive_name = f"runs/{run_dir.name}/{artifact_name}"
                    if add_file_to_zip(archive, source, archive_name):
                        included_files.append(archive_name)

    STORE.register_run_artifact(
        user["id"],
        str(export_dir),
        workflow="CASE-EXPORT",
        case_id=case_record["id"],
        source_action="case.export",
    )
    STORE.audit(
        user["id"],
        case_record["id"],
        "case.export",
        {"output_path": path_for_ui(bundle_path), "file_count": len(included_files)},
    )
    append_run_log(
        "case.export",
        user_id=user["id"],
        case_id=case_record["id"],
        details={
            "run_dir": path_for_ui(export_dir),
            "output_path": path_for_ui(bundle_path),
            "file_count": len(included_files),
            "status": "success",
        },
    )
    manifest["artifacts"]["included_files"] = included_files
    return {
        "run_dir": path_for_ui(export_dir),
        "output_path": path_for_ui(bundle_path),
        "manifest": manifest,
    }


def workspace_backup_file_name():
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    return f"workspace-backup-{stamp}.zip"


def workspace_backup_activity(user_id):
    """Read the owner's complete activity stream without the UI's recent filter."""
    if not RUN_LOG_PATH.exists():
        return []
    entries = []
    with RUN_LOG_PATH.open(encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError("Workspace activity log is invalid.") from exc
            if not isinstance(entry, dict):
                raise ValueError("Workspace activity log is invalid.")
            if entry.get("user_id") == user_id:
                entries.append(entry)
    entries.sort(key=lambda item: item.get("timestamp", ""), reverse=True)
    return entries


@store_lifecycle_operation
def build_workspace_backup_bundle(user):
    cases = STORE.list_cases(user["id"])
    uploads = STORE.list_uploads(user["id"])
    audit_logs = [parse_audit_log_entry(item) for item in STORE.list_audit_logs(user["id"], limit=None)]
    recent_activity = workspace_backup_activity(user["id"])
    run_artifacts = STORE.list_run_artifacts(user["id"], limit=None)

    export_dir = create_run_dir(run_root=RUN_ROOT, workflow_id="WORKSPACE-BACKUP")
    bundle_path = export_dir / workspace_backup_file_name()
    staged_path = export_dir / ".workspace-backup.partial"
    workspace_payload = {
        "cases": cases,
        "uploads": [],
        "audit_logs": audit_logs,
        "run_artifacts": [],
        "recent_activity": recent_activity,
    }

    artifact_names = [
            "input.json",
            "prompt_package.txt",
            "metadata.json",
            "raw_output.txt",
            "clean_output.md",
            "structured_output.json",
            "structured_check.json",
            "safety_check.json",
            "output.docx",
            "docx_check.json",
            CURRENT_DOCUMENT_FILENAME,
            "filled_template.docx",
            "template_draft.json",
            "template_fill_report.json",
    ]
    max_entries = workspace_backup_resource_limit("WORKBENCH_BACKUP_MAX_ENTRIES", WORKSPACE_BACKUP_MAX_ENTRIES)
    max_entry_bytes = workspace_backup_resource_limit("WORKBENCH_BACKUP_MAX_ENTRY_BYTES", WORKSPACE_BACKUP_MAX_ENTRY_BYTES)
    max_total_bytes = workspace_backup_resource_limit("WORKBENCH_BACKUP_MAX_TOTAL_BYTES", WORKSPACE_BACKUP_MAX_TOTAL_BYTES)
    source_count = 2  # manifest.json and workspace.json also consume archive entries.
    source_bytes = 0

    def write_source(archive, source, archive_path, approved_root):
        nonlocal source_count, source_bytes
        source = Path(source)
        if not source.is_file() or not is_relative_to(source, approved_root):
            raise ValueError("Workspace backup source is missing or unavailable.")
        size = source.stat().st_size
        source_count += 1
        source_bytes += size
        if source_count > max_entries or size > max_entry_bytes or source_bytes > max_total_bytes:
            raise ValueError("Workspace backup exceeds configured resource limits.")
        archive.write(source, archive_path)

    try:
        with zipfile.ZipFile(staged_path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for upload in uploads:
                archive_path = workspace_upload_archive_name(upload)
                write_source(archive, upload["stored_path"], archive_path, STORE.upload_root)
                workspace_payload["uploads"].append({**upload, "archive_path": archive_path})

            for record in run_artifacts:
                run_dir = Path(record["run_dir"])
                files = []
                with locked_document_run(run_dir):
                    if (not run_dir.is_dir() or not is_relative_to(run_dir, RUN_ROOT)
                            or not STORE.get_run_artifact(user["id"], str(run_dir))):
                        raise ValueError("Workspace backup run source is missing or unavailable.")
                    for artifact_name in artifact_names:
                        source = run_dir / artifact_name
                        if source.exists():
                            write_source(archive, source, f"runs/{run_dir.name}/{artifact_name}", RUN_ROOT)
                            files.append(artifact_name)
                    # Older exports retain their registry metadata, but never embed ZIPs recursively.
                    if not files and record.get("workflow") not in {"WORKSPACE-BACKUP", "CASE-EXPORT"}:
                        raise ValueError("Workspace backup run source is missing or unavailable.")
                    metadata = read_json_artifact(run_dir / "metadata.json", [])
                    docx_check = read_json_artifact(run_dir / "docx_check.json", [])
                    safety_check = read_json_artifact(run_dir / "safety_check.json", [])
                    metadata = metadata if isinstance(metadata, dict) else {}
                    docx_check = docx_check if isinstance(docx_check, dict) else {}
                    safety_check = safety_check if isinstance(safety_check, dict) else {}
                    if ((metadata.get("docx_status") == "PASS" or docx_check.get("status") == "PASS")
                            and "output.docx" not in files):
                        raise ValueError("Workspace backup is missing a generated DOCX source.")
                    # --no-clean also produces status=success. Require clean text only
                    # when recorded checks establish that the cleaning stage ran.
                    if (metadata.get("status") == "success"
                            and (metadata.get("safety_status") in ("PASS", "WARN", "FAIL")
                                 or safety_check.get("status") in ("PASS", "WARN", "FAIL"))
                            and "clean_output.md" not in files):
                        raise ValueError("Workspace backup is missing a generated clean-text source.")
                workspace_payload["run_artifacts"].append({**record, "run_name": run_dir.name, "files": files})

            manifest = {
                "version": WORKSPACE_BACKUP_VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "counts": {
                    "cases": len(workspace_payload["cases"]),
                    "uploads": len(workspace_payload["uploads"]),
                    "audit_logs": len(workspace_payload["audit_logs"]),
                    "runs": len(workspace_payload["run_artifacts"]),
                    "recent_activity": len(workspace_payload["recent_activity"]),
                },
            }
            archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
            archive.writestr("workspace.json", json.dumps(workspace_payload, ensure_ascii=False, indent=2))

        compressed_bytes = staged_path.stat().st_size
        encoded_bytes = ((compressed_bytes + 2) // 3) * 4
        if (compressed_bytes > workspace_backup_resource_limit(
                "WORKBENCH_BACKUP_MAX_COMPRESSED_BYTES", WORKSPACE_BACKUP_MAX_COMPRESSED_BYTES)
                or encoded_bytes > workspace_backup_resource_limit(
                    "WORKBENCH_BACKUP_MAX_BASE64_BYTES", WORKSPACE_BACKUP_MAX_BASE64_BYTES)):
            raise ValueError("Workspace backup exceeds configured resource limits.")
        with zipfile.ZipFile(staged_path) as archive:
            validate_workspace_backup_archive(archive, manifest, workspace_payload)
        os.replace(staged_path, bundle_path)
    except Exception as exc:
        safe_rmtree(export_dir, RUN_ROOT)
        if isinstance(exc, (OSError, zipfile.BadZipFile)):
            raise ValueError("Workspace backup source is missing or unavailable.") from exc
        raise

    STORE.register_run_artifact(
        user["id"],
        str(export_dir),
        workflow="WORKSPACE-BACKUP",
        source_action="workspace.export",
    )
    STORE.import_audit_log(
        user["id"],
        None,
        "workspace.export",
        {"output_path": path_for_ui(bundle_path), "counts": manifest["counts"]},
    )
    append_run_log(
        "workspace.export",
        user_id=user["id"],
        details={"run_dir": path_for_ui(export_dir), "output_path": path_for_ui(bundle_path), "status": "success"},
    )
    return {"run_dir": path_for_ui(export_dir), "output_path": path_for_ui(bundle_path), "manifest": manifest}


def safe_rmtree(target, approved_root):
    target = Path(target).resolve()
    approved_root = Path(approved_root).resolve()
    if not target.exists():
        return
    if not is_relative_to(target, approved_root):
        raise PermissionError("Refusing to delete outside approved workspace roots.")
    shutil.rmtree(target)


def workspace_backup_resource_limit(env_name, default):
    raw_value = os.environ.get(env_name)
    if raw_value in (None, ""):
        return default
    try:
        value = int(raw_value)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def validate_workspace_backup_resources(archive):
    """Validate ZIP metadata before reading any member from a restore bundle."""
    infos = archive.infolist()
    if len(infos) > workspace_backup_resource_limit(
        "WORKBENCH_BACKUP_MAX_ENTRIES", WORKSPACE_BACKUP_MAX_ENTRIES
    ):
        raise ValueError("Workspace backup exceeds configured resource limits.")

    max_entry_bytes = workspace_backup_resource_limit(
        "WORKBENCH_BACKUP_MAX_ENTRY_BYTES", WORKSPACE_BACKUP_MAX_ENTRY_BYTES
    )
    max_total_bytes = workspace_backup_resource_limit(
        "WORKBENCH_BACKUP_MAX_TOTAL_BYTES", WORKSPACE_BACKUP_MAX_TOTAL_BYTES
    )
    archive_names = set()
    normalized_names = set()
    total_bytes = 0
    for info in infos:
        raw_name = info.filename
        if (
            not isinstance(raw_name, str)
            or not raw_name
            or "\x00" in raw_name
            or raw_name.endswith("/")
        ):
            raise ValueError("Workspace backup contains an unsafe archive entry.")
        normalized_name = raw_name.replace("\\", "/")
        parts = normalized_name.split("/")
        if (
            normalized_name != raw_name
            or normalized_name.startswith("/")
            or re.match(r"^[A-Za-z]:[\\/]", normalized_name)
            or any(not part or part in {".", ".."} for part in parts)
        ):
            raise ValueError("Workspace backup contains an unsafe archive entry.")
        try:
            for part in parts:
                portable_filename_component(part, kind="archive")
        except ValueError as exc:
            raise ValueError("Workspace backup contains an unsafe archive entry.") from exc
        collision_key = normalized_name.casefold()
        if collision_key in normalized_names:
            raise ValueError("Workspace backup contains duplicate archive entries.")
        normalized_names.add(collision_key)
        try:
            entry_size = int(info.file_size)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Workspace backup contains an invalid archive entry.")
        if entry_size < 0 or entry_size > max_entry_bytes:
            raise ValueError("Workspace backup exceeds configured resource limits.")
        total_bytes += entry_size
        if total_bytes > max_total_bytes:
            raise ValueError("Workspace backup exceeds configured resource limits.")
        archive_names.add(raw_name)
    return archive_names


def rewrite_path_values(value, path_map):
    if isinstance(value, dict):
        return {key: rewrite_path_values(item, path_map) for key, item in value.items()}
    if isinstance(value, list):
        return [rewrite_path_values(item, path_map) for item in value]
    if isinstance(value, str):
        return path_map.get(value, value)
    return value


def validated_backup_file_name(name, kind):
    return portable_filename_component(name, kind=kind)


def validate_backup_document_source(upload, raw):
    suffix = Path(upload["original_name"]).suffix.lower()
    mime = {".pdf": "application/pdf", ".doc": "application/msword",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}.get(suffix)
    digest = upload.get("source_sha256")
    confirmation = upload.get("confirmation_id")
    if (upload.get("case_id") is None or not mime or upload.get("content_type") != mime
            or len(raw) == 0 or len(raw) > 8 * 1024 * 1024
            or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
            or hashlib.sha256(raw).hexdigest() != digest
            or not isinstance(confirmation, str) or not re.fullmatch(r"[a-f0-9]{48}", confirmation)
            or upload.get("image_sha256") is not None):
        raise ValueError("Workspace backup document material is invalid.")
    if ((suffix == ".pdf" and not raw.startswith(b"%PDF-"))
            or (suffix == ".doc" and not raw.startswith(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"))
            or (suffix == ".docx" and not zipfile.is_zipfile(io.BytesIO(raw)))):
        raise ValueError("Workspace backup document material is invalid.")
    try:
        manifest_json = upload["source_manifest"]
        if not isinstance(manifest_json, str):
            raise ValueError()
        source_manifest = json.loads(manifest_json)
        if (not isinstance(source_manifest, dict)
                or set(source_manifest) not in ({"schema", "pages", "warnings"},
                                                {"schema", "pages", "warnings", "review_status"})
                or source_manifest["schema"] != "document-source/v1"
                or source_manifest.get("review_status", "reviewed") not in ("reviewed", "unreviewed")):
            raise ValueError()
        pages = source_manifest["pages"]
        warnings = source_manifest["warnings"]
        if (not isinstance(pages, list) or not 1 <= len(pages) <= 12
                or not isinstance(warnings, list) or len(warnings) > 12
                or any(not isinstance(item, str) or len(item) > 1000 for item in warnings)):
            raise ValueError()
        parts = []
        chars = 0
        for number, page in enumerate(pages, 1):
            if (not isinstance(page, dict) or set(page) != {"page_number", "method", "text"}
                    or type(page["page_number"]) is not int or page["page_number"] != number
                    or page["method"] not in {"native", "ocr", "blank"}
                    or not isinstance(page["text"], str)):
                raise ValueError()
            chars += len(page["text"])
            if chars > 50000:
                raise ValueError()
            if page["text"].strip():
                parts.append(f"【第 {number} 页】\n{page['text']}")
        confirmed = "\n\n".join(parts)
        if not confirmed or len(confirmed) > 50000 or upload.get("confirmed_text") != confirmed:
            raise ValueError()
        if manifest_json != json.dumps(source_manifest, ensure_ascii=False, sort_keys=True, separators=(",", ":")):
            raise ValueError()
    except (KeyError, TypeError, ValueError, UnicodeError):
        raise ValueError("Workspace backup document manifest is invalid.") from None


def validate_workspace_backup_archive(archive, manifest, workspace, *, archive_names=None):
    if not isinstance(manifest, dict):
        raise ValueError("Workspace backup manifest must be an object.")
    if manifest.get("version") != WORKSPACE_BACKUP_VERSION:
        raise ValueError("Unsupported workspace backup version.")
    if not isinstance(workspace, dict):
        raise ValueError("Workspace backup workspace must be an object.")

    collections = (
        "cases",
        "uploads",
        "audit_logs",
        "run_artifacts",
        "recent_activity",
    )
    for collection_name in collections:
        if not isinstance(workspace.get(collection_name), list):
            raise ValueError(f"Workspace backup {collection_name} must be a list.")

    counts = manifest.get("counts", {})
    if not isinstance(counts, dict):
        raise ValueError("Workspace backup manifest counts must be an object.")
    for key, value in counts.items():
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError("Workspace backup manifest counts are invalid.")

    archive_names = (
        validate_workspace_backup_resources(archive)
        if archive_names is None
        else archive_names
    )
    expected_names = {"manifest.json", "workspace.json"}
    seen_upload_targets = set()
    seen_upload_ids = set()
    seen_run_names = set()
    seen_case_ids = set()
    upload_id_map = {}
    upload_archive_paths = {}
    upload_safe_names = {}
    upload_declared_sizes = {}
    run_archive_paths = {}

    def require_int(value, field, *, allow_none=False):
        if allow_none and value is None:
            return
        if isinstance(value, bool) or not isinstance(value, int):
            raise ValueError(f"Workspace backup {field} must be an integer.")

    def optional_string(record, field):
        if field in record and record[field] is not None and not isinstance(record[field], str):
            raise ValueError(f"Workspace backup {field} must be a string.")

    def required_string(value, field):
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"Workspace backup {field} must be a non-empty string.")

    cases = workspace["cases"]
    for index, case_record in enumerate(cases):
        if not isinstance(case_record, dict):
            raise ValueError(f"Workspace backup cases[{index}] must be an object.")
        if "id" not in case_record:
            raise ValueError(f"Workspace backup cases[{index}] is missing id.")
        require_int(case_record["id"], f"cases[{index}].id")
        if case_record["id"] in seen_case_ids:
            raise ValueError(f"Duplicate case id in workspace backup: {case_record['id']}.")
        seen_case_ids.add(case_record["id"])
        for field in ("title", "client_code", "notes", "created_at", "updated_at"):
            optional_string(case_record, field)

    for index, upload in enumerate(workspace["uploads"]):
        if not isinstance(upload, dict):
            raise ValueError(f"Workspace backup uploads[{index}] must be an object.")
        for field in ("id", "case_id", "original_name", "archive_path"):
            if field not in upload:
                raise ValueError(f"Workspace backup uploads[{index}] is missing {field}.")
        require_int(upload["id"], f"uploads[{index}].id")
        if upload["id"] in seen_upload_ids:
            raise ValueError(f"Duplicate upload id in workspace backup: {upload['id']}.")
        seen_upload_ids.add(upload["id"])
        require_int(upload["case_id"], f"uploads[{index}].case_id", allow_none=True)
        if upload["case_id"] is not None and upload["case_id"] not in seen_case_ids:
            raise ValueError(f"Workspace backup uploads[{index}] references an unknown case.")
        required_string(upload["original_name"], f"uploads[{index}].original_name")
        required_string(upload["archive_path"], f"uploads[{index}].archive_path")
        optional_string(upload, "content_type")
        optional_string(upload, "stored_path")
        optional_string(upload, "created_at")
        if "size_bytes" in upload:
            require_int(upload["size_bytes"], f"uploads[{index}].size_bytes")
            if not 0 <= upload["size_bytes"] <= WORKSPACE_BACKUP_MAX_SIGNED_SIZE:
                raise ValueError("Workspace backup upload size is invalid.")
            upload_declared_sizes[upload["id"]] = upload["size_bytes"]
        archive_path = canonical_workspace_archive_path(upload.get("archive_path"))
        legacy_name, safe_name = validated_upload_display_name(upload.get("original_name"))
        legacy_path = f"uploads/{legacy_name}" if legacy_name else None
        unique_path = f"uploads/{upload['id']}-{safe_name}"
        if archive_path not in {legacy_path, unique_path}:
            raise ValueError("Workspace backup upload archive_path is invalid.")
        collision_key = archive_path.casefold()
        if collision_key in seen_upload_targets:
            raise ValueError("Duplicate upload archive_path in workspace backup.")
        seen_upload_targets.add(collision_key)
        expected_names.add(archive_path)
        upload_archive_paths[upload["id"]] = archive_path
        upload_safe_names[upload["id"]] = safe_name
        upload_id_map[upload["id"]] = upload["id"]
        upload_id_map[str(upload["id"])] = upload["id"]

    for index, log in enumerate(workspace["audit_logs"]):
        if not isinstance(log, dict):
            raise ValueError(f"Workspace backup audit_logs[{index}] must be an object.")
        if "case_id" in log:
            require_int(log["case_id"], f"audit_logs[{index}].case_id", allow_none=True)
            if log["case_id"] is not None and log["case_id"] not in seen_case_ids:
                raise ValueError(f"Workspace backup audit_logs[{index}] references an unknown case.")
        optional_string(log, "action")
        optional_string(log, "created_at")
        if "details" in log and not isinstance(log["details"], dict):
            raise ValueError(f"Workspace backup audit_logs[{index}].details must be an object.")

    current_documents = []
    for index, artifact in enumerate(workspace["run_artifacts"]):
        if not isinstance(artifact, dict):
            raise ValueError(f"Workspace backup run_artifacts[{index}] must be an object.")
        for field in ("run_dir", "run_name", "files"):
            if field not in artifact:
                raise ValueError(f"Workspace backup run_artifacts[{index}] is missing {field}.")
        required_string(artifact["run_dir"], f"run_artifacts[{index}].run_dir")
        required_string(artifact["run_name"], f"run_artifacts[{index}].run_name")
        optional_string(artifact, "workflow")
        optional_string(artifact, "source_action")
        optional_string(artifact, "created_at")
        require_int(artifact.get("case_id"), f"run_artifacts[{index}].case_id", allow_none=True)
        if artifact.get("case_id") is not None and artifact["case_id"] not in seen_case_ids:
            raise ValueError(f"Workspace backup run_artifacts[{index}] references an unknown case.")
        run_name = validated_backup_file_name(artifact.get("run_name"), "run")
        if run_name in seen_run_names:
            raise ValueError("Duplicate run_name in workspace backup.")
        seen_run_names.add(run_name)
        files = artifact["files"]
        if not isinstance(files, list):
            raise ValueError(f"Workspace backup run_artifacts[{index}].files must be a list.")
        seen_filenames = set()
        for filename in files:
            if not isinstance(filename, str):
                raise ValueError(f"Workspace backup run_artifacts[{index}].files must contain strings.")
            safe_filename = validated_backup_file_name(filename, "run artifact")
            if safe_filename in seen_filenames:
                raise ValueError("Duplicate run artifact in workspace backup.")
            seen_filenames.add(safe_filename)
            archive_path = f"runs/{run_name}/{safe_filename}"
            expected_names.add(archive_path)
            run_archive_paths[(run_name, safe_filename)] = archive_path
            if safe_filename == CURRENT_DOCUMENT_FILENAME:
                current_documents.append((run_name, archive_path))

    for index, entry in enumerate(workspace["recent_activity"]):
        if not isinstance(entry, dict):
            raise ValueError(f"Workspace backup recent_activity[{index}] must be an object.")
        for field in ("timestamp", "action"):
            optional_string(entry, field)
        if "user_id" in entry:
            require_int(entry["user_id"], f"recent_activity[{index}].user_id")
        if "case_id" in entry:
            require_int(entry["case_id"], f"recent_activity[{index}].case_id", allow_none=True)
            if entry["case_id"] is not None and entry["case_id"] not in seen_case_ids:
                raise ValueError(f"Workspace backup recent_activity[{index}] references an unknown case.")
        if "details" in entry and not isinstance(entry["details"], dict):
            raise ValueError(f"Workspace backup recent_activity[{index}].details must be an object.")

    count_lengths = {
        "cases": len(cases),
        "uploads": len(workspace["uploads"]),
        "audit_logs": len(workspace["audit_logs"]),
        "runs": len(workspace["run_artifacts"]),
        "recent_activity": len(workspace["recent_activity"]),
    }
    for key, actual_length in count_lengths.items():
        if key in counts and counts[key] != actual_length:
            raise ValueError(f"Workspace backup manifest count {key} does not match workspace data.")

    missing_names = sorted(name for name in expected_names if name not in archive_names)
    if missing_names:
        raise ValueError("Workspace backup is missing required archive entries.")

    current_document_paths = {archive_path for _run_name, archive_path in current_documents}
    entry_bytes = {}
    for archive_path in sorted(expected_names):
        try:
            raw_entry = archive.read(archive_path)
            entry_bytes[archive_path] = raw_entry
            if archive_path in current_document_paths:
                run_name = archive_path.split("/", 2)[1]
                rewrite_restored_document(
                    raw_entry,
                    run_name,
                    upload_id_map=upload_id_map,
                )
        except (KeyError, OSError, RuntimeError, TypeError, UnicodeDecodeError, ValueError, zipfile.BadZipFile) as exc:
            if archive_path in current_document_paths:
                raise ValueError("Workspace backup current document is invalid.") from exc
            raise ValueError("Workspace backup is invalid.") from exc
    for upload_id, declared_size in upload_declared_sizes.items():
        if len(entry_bytes[upload_archive_paths[upload_id]]) != declared_size:
            raise ValueError("Workspace backup upload size is invalid.")
    confirmation_ids = set()
    for upload in workspace["uploads"]:
        purpose = upload.get("purpose", "template")
        if not isinstance(purpose, str) or purpose not in {"template", "ocr_source", "document_source"}:
            raise ValueError("Workspace backup upload purpose is invalid.")
        if purpose == "template":
            if any(upload.get(field) is not None for field in ("confirmed_text", "image_sha256", "confirmation_id", "source_sha256", "source_manifest")):
                raise ValueError("Workspace backup template metadata is invalid.")
            continue
        if purpose == "document_source":
            raw = entry_bytes[upload_archive_paths[upload["id"]]]
            validate_backup_document_source(upload, raw)
            confirmation = upload["confirmation_id"]
            if confirmation in confirmation_ids:
                raise ValueError("Workspace backup duplicate confirmation ID.")
            confirmation_ids.add(confirmation)
            continue
        if upload.get("source_sha256") is not None or upload.get("source_manifest") is not None:
            raise ValueError("Workspace backup OCR metadata is invalid.")
        text, digest, confirmation = (upload.get(field) for field in ("confirmed_text", "image_sha256", "confirmation_id"))
        raw = entry_bytes[upload_archive_paths[upload["id"]]]
        if (upload.get("case_id") is None or upload.get("content_type") != "image/webp"
                or not isinstance(text, str) or not text.strip() or len(text) > 50000
                or not isinstance(digest, str) or not re.fullmatch(r"[a-f0-9]{64}", digest)
                or hashlib.sha256(raw).hexdigest() != digest
                or not isinstance(confirmation, str) or not re.fullmatch(r"[a-f0-9]{48}", confirmation)
                or confirmation in confirmation_ids or len(raw) > 4 * 1024 * 1024
                or not raw.startswith(b"RIFF") or raw[8:12] != b"WEBP"):
            raise ValueError("Workspace backup OCR material is invalid.")
        # Validate the image itself without recompressing or changing saved bytes.
        try:
            from PIL import Image
            with Image.open(io.BytesIO(raw)) as image:
                if (image.format != "WEBP" or getattr(image, "is_animated", False)
                        or max(image.size) > 12000 or image.width * image.height > 24000000
                        or any(image.info.get(key) for key in ("exif", "xmp", "icc_profile"))):
                    raise ValueError()
                image.load()
        except Exception:
            raise ValueError("Workspace backup OCR image is invalid or image support is unavailable.") from None
        confirmation_ids.add(confirmation)
    return {
        "entries": entry_bytes,
        "upload_archive_paths": upload_archive_paths,
        "upload_safe_names": upload_safe_names,
        "run_archive_paths": run_archive_paths,
    }


def rewrite_restored_document(raw_bytes, run_id, upload_id_map=None):
    try:
        document = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Workspace backup current document is invalid JSON.") from exc
    if not isinstance(document, dict):
        raise ValueError("Workspace backup current document must be an object.")
    module = get_document_module()
    if module is not None:
        try:
            document = module.normalize_document(document)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Workspace backup current document is invalid.") from exc
    else:
        if document.get("schema") != "web-workbench-document/v1":
            raise ValueError("Workspace backup current document is invalid.")
        if not isinstance(document.get("revision"), int) or isinstance(document.get("revision"), bool) or document["revision"] < 0:
            raise ValueError("Workspace backup current document is invalid.")
        if not isinstance(document.get("blocks"), list):
            raise ValueError("Workspace backup current document is invalid.")
    document["document_id"] = run_id
    template_ref = document.get("template_ref")
    if isinstance(template_ref, str) and template_ref.startswith("upload:"):
        old_upload_id = template_ref.split(":", 1)[1]
        mapped_upload_id = (upload_id_map or {}).get(old_upload_id)
        if mapped_upload_id is None:
            try:
                mapped_upload_id = (upload_id_map or {}).get(int(old_upload_id))
            except (TypeError, ValueError):
                mapped_upload_id = None
        document["template_ref"] = f"upload:{mapped_upload_id}" if mapped_upload_id is not None else None
    elif isinstance(template_ref, str) and (template_ref.startswith("/") or re.match(r"^[A-Za-z]:[\\/]", template_ref)):
        document["template_ref"] = None
    if module is not None:
        try:
            document = module.normalize_document(document)
        except (ValueError, TypeError, KeyError) as exc:
            raise ValueError("Workspace backup current document is invalid.") from exc
    return (json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def rewrite_run_log_for_user(user_id, replacement_entries=None):
    replacement_entries = replacement_entries or []
    entries = []
    if RUN_LOG_PATH.exists():
        for line in RUN_LOG_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("user_id") == user_id:
                continue
            entries.append(entry)
    entries.extend(replacement_entries)
    entries.sort(key=lambda item: item.get("timestamp", ""))
    RUN_LOG_PATH.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries),
        encoding="utf-8",
    )


def prune_run_log_for_case(user_id, case_id, replacement_entries=None):
    replacement_entries = replacement_entries or []
    entries = []
    if RUN_LOG_PATH.exists():
        for line in RUN_LOG_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("user_id") == user_id and entry.get("case_id") == case_id:
                continue
            entries.append(entry)
    entries.extend(replacement_entries)
    entries.sort(key=lambda item: item.get("timestamp", ""))
    RUN_LOG_PATH.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries),
        encoding="utf-8",
    )


def prune_run_log_before(user_id, before, replacement_entries=None):
    replacement_entries = replacement_entries or []
    cutoff = before if isinstance(before, datetime) else parse_iso(str(before))
    entries = []
    if RUN_LOG_PATH.exists():
        for line in RUN_LOG_PATH.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue
            if entry.get("user_id") == user_id:
                timestamp = entry.get("timestamp")
                if timestamp:
                    try:
                        if parse_iso(timestamp) < cutoff:
                            continue
                    except ValueError:
                        pass
            entries.append(entry)
    entries.extend(replacement_entries)
    entries.sort(key=lambda item: item.get("timestamp", ""))
    RUN_LOG_PATH.write_text(
        "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in entries),
        encoding="utf-8",
    )


def summarize_workspace_status(user):
    summary = STORE.workspace_summary(user["id"])
    recent_activity_count = len(list_recent_runs(user["id"], limit=500))
    upload_bytes = summary.pop("upload_bytes", 0)
    run_bytes = 0
    for record in STORE.list_run_artifacts(user["id"], limit=None):
        run_dir = Path(record["run_dir"])
        if run_dir.is_dir() and is_relative_to(run_dir, RUN_ROOT):
            run_bytes += directory_size(run_dir)
    summary["counts"]["recent_activity"] = recent_activity_count
    summary["storage"] = {
        "uploads_bytes": upload_bytes,
        "run_artifacts_bytes": run_bytes,
        "total_bytes": upload_bytes + run_bytes,
    }
    return summary


@store_lifecycle_operation
def reset_workspace_data(user):
    cases = STORE.list_cases(user["id"])
    uploads = STORE.list_uploads(user["id"])
    run_artifacts = STORE.list_run_artifacts(user["id"], limit=None)
    audit_logs = STORE.list_audit_logs(user["id"], limit=None)
    recent_activity_count = len(workspace_backup_activity(user["id"]))

    with locked_document_runs(run_artifacts):
        delete_current_documents_for_runs(run_artifacts)
        for record in run_artifacts:
            run_dir = Path(record["run_dir"])
            if run_dir.exists():
                safe_rmtree(run_dir, RUN_ROOT)
        upload_root = user_upload_root(user["id"])
        if upload_root.exists():
            safe_rmtree(upload_root, active_upload_root())
        STORE.clear_workspace(user["id"])
    rewrite_run_log_for_user(user["id"])
    STORE.import_audit_log(
        user["id"],
        None,
        "workspace.reset",
        {
            "counts": {
                "cases": len(cases),
                "uploads": len(uploads),
                "run_artifacts": len(run_artifacts),
                "audit_logs": len(audit_logs),
                "recent_activity": recent_activity_count,
            }
        },
    )
    append_run_log("workspace.reset", user_id=user["id"], details={"status": "success"})
    return {
        "counts": {
            "cases": len(cases),
            "uploads": len(uploads),
            "run_artifacts": len(run_artifacts),
            "audit_logs": len(audit_logs),
            "recent_activity": recent_activity_count,
        }
    }


@store_lifecycle_operation
def prune_workspace_retention(user):
    policy = workspace_policy()
    retention_days = policy.get("retention_days")
    if not retention_days:
        raise ValueError("WORKBENCH_RETENTION_DAYS is not configured for this deployment.")
    cutoff = utc_now() - timedelta(days=retention_days)
    run_records = STORE.list_run_artifacts(user["id"], limit=None)
    with locked_document_runs(run_records):
        pruned = STORE.prune_workspace_data(user["id"], cutoff)
    prune_run_log_before(user["id"], cutoff)
    STORE.import_audit_log(
        user["id"],
        None,
        "workspace.prune",
        {
            "cutoff": pruned["cutoff"],
            "retention_days": retention_days,
            "counts": pruned["counts"],
            "bytes_removed": pruned["bytes_removed"],
        },
    )
    append_run_log(
        "workspace.prune",
        user_id=user["id"],
        details={
            "status": "success",
            "cutoff": pruned["cutoff"],
            "retention_days": retention_days,
            "counts": pruned["counts"],
        },
    )
    return {
        "policy": policy,
        "summary": summarize_workspace_status(user),
        "pruned": pruned,
    }


@store_lifecycle_operation
def restore_workspace_backup_bundle(user, backup_path):
    try:
        if Path(backup_path).stat().st_size > workspace_backup_resource_limit(
            "WORKBENCH_BACKUP_MAX_COMPRESSED_BYTES", WORKSPACE_BACKUP_MAX_COMPRESSED_BYTES
        ):
            raise ValueError("Workspace backup exceeds configured resource limits.")
    except FileNotFoundError:
        raise
    with zipfile.ZipFile(backup_path) as archive:
        archive_names = validate_workspace_backup_resources(archive)
        try:
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            workspace = json.loads(archive.read("workspace.json").decode("utf-8"))
        except (KeyError, OSError, RuntimeError, UnicodeDecodeError, ValueError, zipfile.BadZipFile) as exc:
            raise ValueError("Workspace backup is invalid.") from exc
        validated_backup = validate_workspace_backup_archive(
            archive, manifest, workspace, archive_names=archive_names
        )
        entry_bytes = validated_backup["entries"]
        upload_archive_paths = validated_backup["upload_archive_paths"]
        upload_safe_names = validated_backup["upload_safe_names"]
        run_archive_paths = validated_backup["run_archive_paths"]

        existing_run_records = STORE.list_run_artifacts(user["id"], limit=None)
        with locked_document_runs(existing_run_records):
            delete_current_documents_for_runs(existing_run_records)
            for record in existing_run_records:
                run_dir = Path(record["run_dir"])
                if run_dir.exists():
                    safe_rmtree(run_dir, RUN_ROOT)
            upload_root = user_upload_root(user["id"])
            if upload_root.exists():
                safe_rmtree(upload_root, active_upload_root())
            STORE.clear_workspace(user["id"])
        rewrite_run_log_for_user(user["id"])

        case_id_map = {}
        path_map = {}
        upload_id_map = {}
        for case_record in workspace.get("cases", []):
            imported = STORE.import_case(
                user["id"],
                str(case_record.get("title") or "Untitled case"),
                client_code=str(case_record.get("client_code") or ""),
                notes=str(case_record.get("notes") or ""),
                created_at=case_record.get("created_at"),
                updated_at=case_record.get("updated_at"),
            )
            case_id_map[case_record.get("id")] = imported["id"]

        for upload in workspace.get("uploads", []):
            upload_id = upload["id"]
            original_name = upload["original_name"]
            archive_path = upload_archive_paths[upload_id]
            upload_bytes = entry_bytes[archive_path]
            case_id = case_id_map.get(upload.get("case_id"))
            case_part = f"case-{case_id}" if case_id else "unassigned"
            target_dir = user_upload_root(user["id"]) / case_part
            target_dir.mkdir(parents=True, exist_ok=True)
            target_path = target_dir / f"{int(upload_id)}-{upload_safe_names[upload_id]}"
            target_path.write_bytes(upload_bytes)
            imported_upload = STORE.import_upload_record(
                user["id"],
                case_id,
                original_name,
                str(target_path),
                content_type=str(upload.get("content_type") or ""),
                size_bytes=len(upload_bytes),
                created_at=upload.get("created_at"),
                purpose=upload.get("purpose", "template"),
                confirmed_text=upload.get("confirmed_text"),
                image_sha256=upload.get("image_sha256"),
                confirmation_id=upload.get("confirmation_id"),
                source_sha256=upload.get("source_sha256"),
                source_manifest=upload.get("source_manifest"),
            )
            path_map[upload.get("stored_path")] = imported_upload["stored_path"]
            upload_id_map[upload.get("id")] = imported_upload["id"]
            upload_id_map[str(upload.get("id"))] = imported_upload["id"]

        for artifact in workspace.get("run_artifacts", []):
            run_name = validated_backup_file_name(artifact.get("run_name"), "run")
            run_dir = create_run_dir(run_root=RUN_ROOT, workflow_id=f"RESTORE-{run_name}")
            for filename in artifact.get("files", []):
                safe_filename = validated_backup_file_name(filename, "run artifact")
                source_name = run_archive_paths[(run_name, safe_filename)]
                target_path = run_dir / safe_filename
                target_path.parent.mkdir(parents=True, exist_ok=True)
                artifact_bytes = entry_bytes[source_name]
                if safe_filename == CURRENT_DOCUMENT_FILENAME:
                    artifact_bytes = rewrite_restored_document(
                        artifact_bytes,
                        run_dir.name,
                        upload_id_map=upload_id_map,
                    )
                target_path.write_bytes(artifact_bytes)
            STORE.register_run_artifact(
                user["id"],
                str(run_dir),
                workflow=str(artifact.get("workflow") or ""),
                case_id=case_id_map.get(artifact.get("case_id")),
                source_action=str(artifact.get("source_action") or ""),
                created_at=artifact.get("created_at"),
            )
            path_map[artifact.get("run_dir")] = str(run_dir.resolve())

        for log in workspace.get("audit_logs", []):
            STORE.import_audit_log(
                user["id"],
                case_id_map.get(log.get("case_id")),
                str(log.get("action") or "workspace.restore"),
                rewrite_path_values(log.get("details") or {}, path_map),
                created_at=log.get("created_at"),
            )

        restored_activity = []
        for entry in workspace.get("recent_activity", []):
            restored_activity.append(
                {
                    "timestamp": entry.get("timestamp") or datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "action": str(entry.get("action") or "workspace.restore"),
                    "user_id": user["id"],
                    "case_id": case_id_map.get(entry.get("case_id")),
                    "details": rewrite_path_values(entry.get("details") or {}, path_map),
                }
            )
        rewrite_run_log_for_user(user["id"], replacement_entries=restored_activity)

    safe_manifest = _safe_export_manifest(manifest, "workspace_backup")
    STORE.import_audit_log(user["id"], None, "workspace.restore", {"counts": safe_manifest["counts"]})
    append_run_log("workspace.restore", user_id=user["id"], details={"status": "success"})
    return {"manifest": safe_manifest, "counts": safe_manifest["counts"]}


@store_lifecycle_operation
def handle_workspace(user, payload=None):
    payload = payload or {}
    action = payload.get("action") or "status"
    if action == "status":
        return json_response(
            {
                "status": "success",
                "policy": workspace_policy(),
                "summary": summarize_workspace_status(user),
            }
        )
    if action == "export":
        try:
            return json_response({"status": "success", **build_workspace_backup_bundle(user)})
        except (ValueError, OSError, zipfile.BadZipFile):
            return contract_error_response(
                400, "workspace_backup_failed",
                "工作区备份未完成，请检查来源文件或备份资源限制后重试。",
            )
    if action == "restore":
        backup_b64 = str(payload.get("backup_base64") or "").strip()
        if not backup_b64:
            return error_response(400, "backup_base64 is required.")
        try:
            encoded_backup = backup_b64.encode("ascii")
        except UnicodeEncodeError:
            return error_response(400, "backup_base64 is not valid base64.")
        if len(encoded_backup) > workspace_backup_resource_limit(
            "WORKBENCH_BACKUP_MAX_BASE64_BYTES", WORKSPACE_BACKUP_MAX_BASE64_BYTES
        ):
            return error_response(400, "Workspace backup exceeds configured resource limits.")
        try:
            backup_bytes = base64.b64decode(encoded_backup, validate=True)
        except Exception:
            return error_response(400, "backup_base64 is not valid base64.")
        if len(backup_bytes) > workspace_backup_resource_limit(
            "WORKBENCH_BACKUP_MAX_COMPRESSED_BYTES", WORKSPACE_BACKUP_MAX_COMPRESSED_BYTES
        ):
            return error_response(400, "Workspace backup exceeds configured resource limits.")
        with tempfile.TemporaryDirectory() as tmp:
            backup_path = Path(tmp) / "workspace-backup.zip"
            backup_path.write_bytes(backup_bytes)
            try:
                result = restore_workspace_backup_bundle(user, backup_path)
            except zipfile.BadZipFile:
                return error_response(400, "Workspace backup is invalid.")
            except (PermissionError, FileNotFoundError, OSError):
                return error_response(400, "Workspace backup could not be restored.")
            except ValueError as exc:
                return error_response(400, str(exc))
        return json_response({"status": "success", **result})
    if action == "prune":
        try:
            result = prune_workspace_retention(user)
        except ValueError as exc:
            return error_response(400, str(exc))
        return json_response({"status": "success", **result})
    if action == "reset":
        confirm_text = str(payload.get("confirm_text") or "").strip()
        if confirm_text != "DELETE WORKSPACE":
            return error_response(400, 'confirm_text must be "DELETE WORKSPACE".')
        return json_response(
            {
                "status": "success",
                "summary": reset_workspace_data(user),
                "policy": workspace_policy(),
            }
        )
    return error_response(400, "Unknown workspace action.")


def handle_runs(user, payload=None):
    payload = payload or {}
    case_id = payload.get("case_id")
    resolved_case_id = None
    if case_id not in (None, ""):
        try:
            resolved_case_id = int(case_id)
        except (TypeError, ValueError):
            return error_response(400, "case_id must be an integer.")
        if not STORE.get_case(user["id"], resolved_case_id):
            return error_response(404, "Case not found.")
    action = payload.get("action") or "list"
    if action == "detail":
        run_id = _web_run_id(payload.get("run_id"))
        run_record = find_web_run_record(user["id"], run_id) if run_id else None
        if not run_record:
            legacy_run_dir = str(payload.get("run_dir") or "").strip()
            if legacy_run_dir:
                run_record = STORE.get_run_artifact(user["id"], legacy_run_dir)
                if run_record:
                    run_id = Path(run_record["run_dir"]).resolve().name
        if not run_id and not payload.get("run_dir"):
            return error_response(400, "run_id is required.")
        if not run_record:
            return error_response(404, "Run not found.")
        if resolved_case_id is not None and run_record.get("case_id") != resolved_case_id:
            return error_response(404, "Run not found.")
        try:
            require_run_dir_access(user["id"], Path(run_record["run_dir"]))
            loaded = load_saved_run_payload(run_record)
            loaded["case_id"] = run_record.get("case_id")
            return json_response({"status": "success", **product_run_payload(loaded)})
        except (FileNotFoundError, PermissionError, ValueError) as exc:
            return error_response(404, "Run not found.")
    run_artifacts = STORE.list_run_artifacts(user["id"], case_id=resolved_case_id)
    return json_response(
        {
            "status": "success",
            "runs": [summarize_run_artifact(record) for record in run_artifacts],
        }
    )


def handle_run_artifact_download(user, run_id, artifact_key):
    run_id = _web_run_id(run_id)
    record = find_web_run_record(user["id"], run_id)
    if not record or artifact_key not in WEB_DOWNLOAD_ARTIFACT_KEYS:
        return error_response(404, "Artifact not found.")
    run_dir = Path(str(record.get("run_dir") or "")).resolve()
    target = run_artifact_path(run_dir, artifact_key, record=record)
    try:
        if target is None:
            raise FileNotFoundError("Artifact not found.")
        require_run_dir_access(user["id"], run_dir)
        if artifact_key in {"docx", "filled_template"} and run_output_is_incomplete(run_dir):
            raise FileNotFoundError("Artifact not found.")
        if not target.is_file():
            raise FileNotFoundError(target)
    except (FileNotFoundError, PermissionError, ValueError):
        return error_response(404, "Artifact not found.")
    return (
        200,
        {
            "Content-Type": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
            "Content-Disposition": safe_content_disposition(target.name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        target.read_bytes(),
    )


def delete_current_documents_for_runs(run_records):
    module = get_document_module()
    if module is None:
        return
    for record in run_records or []:
        run_dir = Path(str(record.get("run_dir") or "")).resolve()
        if not run_dir.is_dir() or not is_relative_to(run_dir, RUN_ROOT):
            continue
        try:
            module.delete_current_document(run_dir)
        except (FileNotFoundError, OSError, ValueError, TypeError):
            # Case/workspace deletion still removes the enclosing authorized run directory.
            continue


@store_lifecycle_operation
def handle_cases(user, payload=None):
    payload = payload or {}
    if payload.get("action") == "demo_catalog":
        return handle_demo_catalog()
    if payload.get("action") == "create":
        case_record = STORE.create_case(
            user["id"],
            str(payload.get("title") or "Untitled case"),
            client_code=str(payload.get("client_code") or ""),
            notes=str(payload.get("notes") or ""),
        )
        append_run_log(
            "case.create",
            user_id=user["id"],
            case_id=case_record["id"],
            details={"title": case_record["title"], "client_code": case_record["client_code"]},
        )
        return json_response({"status": "success", "case": case_record})
    if payload.get("action") == "update":
        case_id = int(payload.get("case_id") or 0)
        case_record = STORE.update_case(
            user["id"],
            case_id,
            title=payload.get("title"),
            client_code=payload.get("client_code"),
            notes=payload.get("notes"),
        )
        if not case_record:
            return error_response(404, "Case not found.")
        append_run_log(
            "case.update",
            user_id=user["id"],
            case_id=case_record["id"],
            details={"title": case_record["title"], "client_code": case_record["client_code"]},
        )
        return json_response({"status": "success", "case": case_record})
    if payload.get("action") == "detail":
        case_id = int(payload.get("case_id") or 0)
        case_record = STORE.get_case(user["id"], case_id)
        if not case_record:
            return error_response(404, "Case not found.")
        run_artifacts = STORE.list_run_artifacts(user["id"], case_id=case_id)
        return json_response(
            {
                "status": "success",
                "case": case_record,
                "uploads": [serialize_upload(item) for item in STORE.list_uploads(user["id"], case_id=case_id)],
                "audit_logs": product_audit_logs(user["id"], case_id=case_id),
                "recent_runs": product_recent_activity(
                    user["id"], list_recent_runs(user["id"], case_id=case_id)
                ),
                "run_artifacts": [summarize_run_artifact(record) for record in run_artifacts],
            }
        )
    if payload.get("action") == "export":
        case_id = int(payload.get("case_id") or 0)
        case_record = STORE.get_case(user["id"], case_id)
        if not case_record:
            return error_response(404, "Case not found.")
        export_payload = build_case_export_bundle(user, case_record)
        return json_response({"status": "success", **export_payload})
    if payload.get("action") == "delete":
        case_id = int(payload.get("case_id") or 0)
        if not STORE.get_case(user["id"], case_id):
            return error_response(404, "Case not found.")
        run_records = STORE.list_run_artifacts(
            user["id"], case_id=case_id, limit=None
        )
        with locked_document_runs(run_records):
            if not STORE.get_case(user["id"], case_id):
                return error_response(404, "Case not found.")
            delete_current_documents_for_runs(run_records)
            deleted = STORE.delete_case(user["id"], case_id)
        if not deleted:
            return error_response(404, "Case not found.")
        deletion_entry = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "action": "case.delete",
            "user_id": user["id"],
            "case_id": None,
            "details": {
                "deleted_case_id": case_id,
                "title": deleted["case"]["title"],
                "client_code": deleted["case"]["client_code"],
                "counts": deleted["counts"],
            },
        }
        prune_run_log_for_case(user["id"], case_id, replacement_entries=[deletion_entry])
        STORE.import_audit_log(
            user["id"],
            None,
            "case.delete",
            {
                "deleted_case_id": case_id,
                "title": deleted["case"]["title"],
                "client_code": deleted["case"]["client_code"],
                "counts": deleted["counts"],
            },
        )
        return json_response(
            {
                "status": "success",
                "deleted_case": deleted["case"],
                "summary": deleted,
                "cases": STORE.list_cases(user["id"]),
            }
        )
    return json_response({"status": "success", "cases": STORE.list_cases(user["id"])})


def ocr_json(payload, status=200):
    return json_response_with_headers(payload, {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"}, status=status)


def ocr_error(error):
    return ocr_json({"status": "error", "code": error.code, "message": error.message}, error.status)


def serialize_document_upload(upload):
    manifest = json.loads(upload["source_manifest"])
    manifest.setdefault("review_status", "reviewed")
    return {**serialize_upload(upload), "confirmed_text": upload["confirmed_text"],
            "source_manifest": manifest}


def document_error(error):
    return ocr_json({"status": "error", "code": error.code, "message": error.message}, error.status)


def handle_document_import_preview(user, payload):
    try:
        draft = DOCUMENT_IMPORT_SERVICE.preview(STORE, user["id"], payload)
        return ocr_json({"status": "success", "draft": draft})
    except (DocumentError, OcrError) as exc:
        return document_error(exc)
    except Exception:
        return document_error(DocumentError("document_unavailable", "文档预览暂不可用。", 502))


def handle_document_import_recognize_page(user, payload):
    try:
        page = DOCUMENT_IMPORT_SERVICE.recognize_page(STORE, user["id"], payload)
        return ocr_json({"status": "success", "page": page})
    except (DocumentError, OcrError) as exc:
        return document_error(exc)
    except Exception:
        return document_error(DocumentError("document_unavailable", "页面识别暂不可用。", 502))


def handle_document_import_confirm(user, payload):
    try:
        upload = DOCUMENT_IMPORT_SERVICE.confirm(STORE, user["id"], payload)
        return ocr_json({"status": "success", "upload": serialize_document_upload(upload)})
    except (DocumentError, OcrError) as exc:
        return document_error(exc)
    except Exception:
        return document_error(DocumentError("save_failed", "保存失败，请稍后重试。", 502))


def handle_document_import_attach(user, payload):
    try:
        upload = DOCUMENT_IMPORT_SERVICE.attach(STORE, user["id"], payload)
        return ocr_json({"status": "success", "upload": serialize_document_upload(upload)})
    except (DocumentError, OcrError) as exc:
        return document_error(exc)
    except Exception:
        return document_error(DocumentError("save_failed", "附件导入失败，请稍后重试。", 502))


def handle_document_import_material(user, upload_id):
    try:
        if not re.fullmatch(r"[0-9]{1,19}", str(upload_id)):
            raise DocumentError("material_not_found", "文档材料不存在或无法访问。", 404)
        result = DOCUMENT_IMPORT_SERVICE.material(STORE, user["id"], int(upload_id))
        return ocr_json({"status": "success", "upload": serialize_document_upload(result["upload"]),
                         "pages": result["pages"], "warnings": result["warnings"]})
    except (DocumentError, OcrError) as exc:
        return document_error(exc)
    except Exception:
        return document_error(DocumentError("material_unavailable", "材料预览暂不可用；原件及已保存文字仍可下载。", 503))


def serialize_ocr_upload(upload):
    return {**serialize_upload(upload), "confirmed_text": upload["confirmed_text"]}


def handle_ocr_preview(user, payload):
    try:
        return ocr_json({"status": "success", "draft": OCR_SERVICE.preview(STORE, user["id"], payload)})
    except OcrError as exc:
        return ocr_error(exc)
    except Exception:
        return ocr_error(OcrError("ocr_unavailable", "识别服务暂不可用。", 502))


def handle_ocr_confirm(user, payload):
    try:
        upload = OCR_SERVICE.confirm(STORE, user["id"], payload)
        return ocr_json({"status": "success", "upload": serialize_ocr_upload(upload)})
    except OcrError as exc:
        return ocr_error(exc)
    except Exception:
        return ocr_error(OcrError("save_failed", "保存失败，请稍后重试。", 502))


def handle_ocr_material(user, upload_id):
    missing = OcrError("material_not_found", "图片材料不存在或无法访问。", 404)
    if isinstance(upload_id, bool) or not isinstance(upload_id, (int, str)):
        return ocr_error(missing)
    if isinstance(upload_id, str):
        if not re.fullmatch(r"[0-9]{1,19}", upload_id):
            return ocr_error(missing)
        upload_id = int(upload_id)
    if not 1 <= upload_id <= (1 << 63) - 1:
        return ocr_error(missing)
    upload = STORE.get_upload(user["id"], upload_id)
    if not upload or upload.get("purpose") != "ocr_source":
        return ocr_error(missing)
    return ocr_json({"status": "success", "upload": serialize_ocr_upload(upload)})


def read_ocr_json_body(handler, max_bytes=MAX_BODY_BYTES):
    try:
        if hasattr(handler.headers, "get_all") and len(handler.headers.get_all("Content-Length", [])) != 1:
            raise ValueError()
        value = handler.headers.get("Content-Length", "")
        if not re.fullmatch(r"[0-9]+", value) or handler.headers.get("Transfer-Encoding"):
            raise ValueError()
        size = int(value)
        if size > max_bytes:
            raise OcrError("body_too_large", "请求超过大小上限。", 413)
        if size <= 0:
            raise ValueError()
        body = handler.rfile.read(size)
        if len(body) != size:
            raise ValueError()
        payload = json.loads(body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError()
        return payload
    except OcrError:
        raise
    except (ValueError, TypeError, UnicodeError, RecursionError):
        raise OcrError("invalid_request", "请求格式无效。") from None


def handle_upload(user, payload):
    filename = str(payload.get("filename") or "").strip()
    content_b64 = str(payload.get("content_base64") or "")
    if not filename or not content_b64:
        return error_response(400, "filename and content_base64 are required.")
    policy = workspace_policy()
    max_upload_bytes = policy["max_upload_bytes"]
    try:
        upload_bytes = len(base64.b64decode(content_b64))
    except Exception:
        return error_response(400, "content_base64 is not valid base64.")
    if upload_bytes > max_upload_bytes:
        return error_response(400, f"Upload exceeds the deployment limit of {max_upload_bytes} bytes.")
    case_id = payload.get("case_id")
    resolved_case_id = None
    if case_id not in (None, ""):
        try:
            resolved_case_id = int(case_id)
        except (TypeError, ValueError):
            return error_response(400, "case_id must be an integer.")
        if not STORE.get_case(user["id"], resolved_case_id):
            return error_response(404, "Case not found.")
    try:
        upload = STORE.store_upload(
            user["id"],
            filename,
            content_b64,
            content_type=str(payload.get("content_type") or ""),
            case_id=resolved_case_id,
        )
    except ValueError as exc:
        return error_response(400, str(exc))
    append_run_log(
        "file.upload",
        user_id=user["id"],
        case_id=resolved_case_id,
        details={
            "original_name": upload["original_name"],
            "stored_path": upload["stored_path"],
            "size_bytes": upload["size_bytes"],
            "content_type": upload["content_type"],
        },
    )
    return json_response({"status": "success", "upload": serialize_upload(upload), "policy": policy})


def handle_uploads(user, payload=None):
    payload = payload or {}
    case_id = payload.get("case_id")
    resolved_case_id = None
    if case_id not in (None, ""):
        try:
            resolved_case_id = int(case_id)
        except (TypeError, ValueError):
            return error_response(400, "case_id must be an integer.")
        if not STORE.get_case(user["id"], resolved_case_id):
            return error_response(404, "Case not found.")
    return json_response(
        {
            "status": "success",
            "uploads": [
                serialize_upload(item)
                for item in STORE.list_uploads(user["id"], case_id=resolved_case_id)
            ],
        }
    )


def handle_upload_download(user, upload_id):
    try:
        normalized_id = int(upload_id)
    except (TypeError, ValueError):
        return error_response(404, "Upload not found.")
    upload = STORE.get_upload(user["id"], normalized_id)
    if not upload:
        return error_response(404, "Upload not found.")
    target = Path(str(upload.get("stored_path") or "")).resolve()
    try:
        if not is_relative_to(target, user_upload_root(user["id"])) or not target.is_file():
            raise FileNotFoundError(target)
    except (FileNotFoundError, PermissionError, ValueError):
        return error_response(404, "Upload not found.")
    return (
        200,
        {
            "Content-Type": upload.get("content_type")
            or mimetypes.guess_type(target.name)[0]
            or "application/octet-stream",
            "Content-Disposition": safe_content_disposition(upload.get("original_name") or target.name),
            "Cache-Control": "no-store",
            "X-Content-Type-Options": "nosniff",
        },
        target.read_bytes(),
    )


def handle_audit_logs(user):
    return json_response({"status": "success", "audit_logs": product_audit_logs(user["id"])})


def list_demo_templates():
    return [demo_template_record(path) for path in sorted(DOCS_ROOT.glob("*.docx"))]


def handle_demo_catalog():
    return json_response(
        {
            "status": "success",
            "scenarios": DEMO_SCENARIOS,
            "templates": list_demo_templates(),
            "privacy_notice": "Use de-identified demo material only. Avoid names, phone numbers, IDs, and real client data in public MVP validation.",
        }
    )


def resolve_static_path(request_path, web_root=WEB_ROOT):
    parsed_path = unquote(urlparse(request_path).path)
    if parsed_path == "/agent-icon.png" and ICON_PATH.exists():
        return ICON_PATH
    if parsed_path == "/":
        parsed_path = "/index.html"

    relative_path = parsed_path.lstrip("/")
    resolved_root = web_root.resolve()
    resolved_path = (resolved_root / relative_path).resolve()

    if resolved_path != resolved_root and resolved_root not in resolved_path.parents:
        raise ValueError("Static path is outside web root.")
    if not resolved_path.is_file():
        raise FileNotFoundError(resolved_path)

    return resolved_path


def handle_file_download(request_path, user=None):
    parsed = urlparse(request_path)
    if not parsed.path.startswith("/files/"):
        return error_response(404, "File endpoint not found.")
    encoded_path = parsed.path[len("/files/") :]
    allowed_roots = [RUN_ROOT, active_upload_root()]
    try:
        target = resolve_download_path(unquote(encoded_path), allowed_roots=allowed_roots)
        authorize_download_path(target, user=user)
        if (is_relative_to(target, RUN_ROOT)
                and target.name in {"output.docx", "filled_template.docx"}
                and run_output_is_incomplete(target.parent)):
            return error_response(404, "Artifact not found.")
    except PermissionError as exc:
        return error_response(403, str(exc))
    body = target.read_bytes()
    return (
        200,
        {
            "Content-Type": mimetypes.guess_type(target.name)[0] or "application/octet-stream",
            "Content-Disposition": safe_content_disposition(target.name),
        },
        body,
    )


def read_json_body(handler):
    content_length = int(handler.headers.get("Content-Length", "0") or "0")
    if content_length <= 0:
        return {}

    body = handler.rfile.read(content_length)
    return json.loads(body.decode("utf-8"))


def send_response_tuple(handler, response):
    status, headers, body = response
    handler.send_response(status)
    for name, value in headers.items():
        handler.send_header(name, value)
    handler.send_header("Content-Length", str(len(body)))
    try:
        handler.end_headers()
        handler.wfile.write(body)
    except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
        # A cancelled browser request can disconnect after processing completed.
        # Only transport disconnects are expected here; other failures propagate.
        handler.close_connection = True


class WorkbenchHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed_path = urlparse(self.path)
        path = parsed_path.path
        query = parse_qs(parsed_path.query)
        ocr_material_match = re.fullmatch(r"/api/ocr/materials/(\d+)", path)
        if ocr_material_match:
            user, error = require_user(self)
            send_response_tuple(self, error or handle_ocr_material(user, ocr_material_match.group(1)))
            return
        document_material_match = re.fullmatch(r"/api/documents/materials/(\d+)", path)
        if document_material_match:
            user, error = require_user(self)
            response = (document_error(DocumentError("authentication_required", "请先登录。", 401)) if error
                        else handle_document_import_material(user, document_material_match.group(1)))
            send_response_tuple(self, response)
            return
        if path == "/health":
            send_response_tuple(self, json_response({"status": "ok"}))
            return
        if path == "/api/session":
            send_response_tuple(self, handle_session(self))
            return
        if path == "/api/admin/users":
            user, error = require_user(self)
            send_response_tuple(self, error or handle_admin_users(user, {"action": "list"}))
            return
        usage_match = re.fullmatch(r"/api/admin/cases/(\d+)/usage", path)
        if usage_match:
            user, error = require_user(self)
            send_response_tuple(self, error or handle_case_usage(user, int(usage_match.group(1))))
            return
        usage_export_match = re.fullmatch(r"/api/admin/cases/(\d+)/usage/export", path)
        if usage_export_match:
            user, error = require_user(self)
            export_format = query.get("format", [""])[0]
            send_response_tuple(
                self,
                error
                or handle_case_usage_export(user, int(usage_export_match.group(1)), export_format),
            )
            return
        upload_download_match = re.fullmatch(r"/api/uploads/(\d+)/download", path)
        if upload_download_match:
            user, error = require_user(self)
            send_response_tuple(
                self,
                error
                or handle_upload_download(user, int(upload_download_match.group(1))),
            )
            return
        if path == "/api/documents":
            user, error = require_user(self)
            run_id = query.get("run_id", [""])[0]
            send_response_tuple(self, error or handle_document_get(user, run_id))
            return
        if path == "/api/documents/download":
            user, error = require_user(self)
            run_id = query.get("run_id", [""])[0]
            send_response_tuple(self, error or handle_document_download(user, run_id))
            return
        run_artifact_match = re.fullmatch(
            r"/api/runs/([A-Za-z0-9][A-Za-z0-9._-]{0,127})/artifacts/([A-Za-z0-9_]+)",
            path,
        )
        if run_artifact_match:
            user, error = require_user(self)
            send_response_tuple(
                self,
                error
                or handle_run_artifact_download(
                    user, run_artifact_match.group(1), run_artifact_match.group(2)
                ),
            )
            return
        if path == f"{MOBILE_API_PREFIX}/session":
            send_response_tuple(self, handle_mobile_session(self))
            return
        if path == f"{MOBILE_API_PREFIX}/cases":
            user, error = require_mobile_user(self)
            send_response_tuple(self, error or handle_mobile_cases(user))
            return
        mobile_case_id = mobile_case_id_from_path(path)
        if mobile_case_id is not None:
            user, error = require_mobile_user(self)
            send_response_tuple(self, error or handle_mobile_case_detail(user, mobile_case_id))
            return
        mobile_run = mobile_run_route(path)
        if mobile_run is not None:
            user, error = require_mobile_user(self)
            if error:
                send_response_tuple(self, error)
            elif mobile_run["artifact_key"]:
                send_response_tuple(
                    self,
                    handle_mobile_artifact_download(user, mobile_run["run_id"], mobile_run["artifact_key"]),
                )
            else:
                send_response_tuple(self, handle_mobile_run_detail(user, mobile_run["run_id"]))
            return
        if path in {"/api/demo-catalog", "/api/demo_catalog"}:
            user, error = require_user(self)
            if error:
                send_response_tuple(self, error)
                return
            send_response_tuple(self, handle_demo_catalog())
            return

        if self.path.startswith("/files/"):
            user, error = require_user(self)
            if error:
                send_response_tuple(self, error)
                return
            try:
                response = handle_file_download(self.path, user=user)
            except FileNotFoundError:
                response = error_response(404, "Download file not found.")
            except PermissionError as exc:
                response = error_response(403, str(exc))
            except Exception as exc:
                response = error_response(400, str(exc))
            send_response_tuple(self, response)
            return

        try:
            static_path = resolve_static_path(self.path)
            content_type = mimetypes.guess_type(static_path.name)[0] or "application/octet-stream"
            body = static_path.read_bytes()
            response = 200, {"Content-Type": content_type}, body
        except FileNotFoundError:
            response = error_response(404, "Static file not found.")
        except Exception as exc:
            response = error_response(400, str(exc))

        send_response_tuple(self, response)

    def do_POST(self):
        path = urlparse(self.path).path
        if path in {"/api/documents/preview", "/api/documents/recognize-page", "/api/documents/confirm", "/api/documents/attach"}:
            user, error = require_user(self)
            if error:
                self.close_connection = True
                send_response_tuple(self, document_error(DocumentError("authentication_required", "请先登录。", 401)))
                return
            try:
                payload = read_ocr_json_body(self, MAX_DOCUMENT_BODY_BYTES)
                handler = {"/api/documents/preview": handle_document_import_preview,
                           "/api/documents/recognize-page": handle_document_import_recognize_page,
                           "/api/documents/confirm": handle_document_import_confirm,
                           "/api/documents/attach": handle_document_import_attach}[path]
                response = handler(user, payload)
            except OcrError as exc:
                self.close_connection = True
                response = document_error(exc)
            send_response_tuple(self, response)
            return
        if path in {"/api/ocr/preview", "/api/ocr/confirm"}:
            user, error = require_user(self)
            if error:
                self.close_connection = True
                send_response_tuple(self, error)
                return
            try:
                payload = read_ocr_json_body(self)
                response = handle_ocr_preview(user, payload) if path.endswith("/preview") else handle_ocr_confirm(user, payload)
            except OcrError as exc:
                self.close_connection = True
                response = ocr_error(exc)
            send_response_tuple(self, response)
            return
        try:
            payload = read_json_body(self)
        except json.JSONDecodeError:
            send_response_tuple(self, error_response(400, "Invalid JSON request."))
            return

        path = urlparse(self.path).path
        if path == f"{MOBILE_API_PREFIX}/login":
            send_response_tuple(self, handle_mobile_login(payload))
            return
        if path == f"{MOBILE_API_PREFIX}/logout":
            send_response_tuple(self, handle_mobile_logout(self))
            return
        if path == f"{MOBILE_API_PREFIX}/cases":
            user, error = require_mobile_user(self)
            send_response_tuple(self, error or handle_mobile_cases(user, payload))
            return
        if path == f"{MOBILE_API_PREFIX}/runs":
            user, error = require_mobile_user(self)
            send_response_tuple(self, error or handle_mobile_run(user, payload))
            return
        if path == "/api/login":
            response = handle_login(payload, handler=self)
            send_response_tuple(self, response)
            return
        if path == "/api/signup":
            response = handle_signup(payload, handler=self)
            send_response_tuple(self, response)
            return
        if path == "/api/recover":
            response = handle_recover(payload, handler=self)
            send_response_tuple(self, response)
            return
        if path == "/api/logout":
            response = handle_logout(self)
            send_response_tuple(self, response)
            return

        user, error = require_user(self)
        if error:
            send_response_tuple(self, error)
            return

        if isinstance(payload, dict):
            payload["user_id"] = user["id"]

        if path == "/api/run":
            response = handle_api_run(payload)
        elif path == "/api/documents":
            response = handle_documents(user, payload)
        elif path == "/api/continue":
            response = handle_continuation(user, payload)
        elif path == "/api/admin/users":
            response = handle_admin_users(user, payload)
        elif path == "/api/render-docx":
            response = _product_document_artifact_response(
                handle_render_docx(payload),
                user,
                "docx",
                "DOCX render failed.",
                requested_run_id=payload.get("run_id"),
            )
        elif path == "/api/fill-template":
            response = _product_document_artifact_response(
                handle_fill_template(payload), user, "filled_template", "Template fill failed."
            )
        elif path == "/api/inspect-template":
            response = handle_inspect_template(payload)
        elif path == "/api/draft-template":
            response = _product_document_artifact_response(
                handle_draft_template(payload), user, "filled_template", "Template draft failed."
            )
        elif path == "/api/cases":
            response = handle_cases(user, payload)
            if str(payload.get("action") or "").strip().lower() == "export":
                response = _product_export_response(response, user, "case_export")
        elif path == "/api/uploads":
            response = _product_upload_response(handle_uploads(user, payload))
        elif path == "/api/runs":
            response = handle_runs(user, payload)
        elif path == "/api/upload":
            response = _product_upload_response(handle_upload(user, payload))
        elif path == "/api/audit":
            response = handle_audit_logs(user)
        elif path in {"/api/demo-catalog", "/api/demo_catalog"}:
            response = handle_demo_catalog()
        elif path == "/api/account":
            response = handle_account(user, payload)
        elif path == "/api/workspace":
            response = handle_workspace(user, payload)
            if str(payload.get("action") or "").strip().lower() == "export":
                response = _product_export_response(response, user, "workspace_backup")
        else:
            response = error_response(404, "Endpoint not found.")

        send_response_tuple(self, response)


def create_server(host="127.0.0.1", port=8765):
    return ThreadingHTTPServer((host, port), WorkbenchHandler)


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Run the local web workbench server.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    return parser.parse_args(argv)


def main(argv=None):
    args = parse_args(argv)
    server = create_server(args.host, args.port)
    print(f"Workbench running at http://{args.host}:{args.port}")
    server.serve_forever()


if __name__ == "__main__":
    raise SystemExit(main())
