"""Read-only source audit. No model calls; synthetic values only; outputs here only."""
from pathlib import Path
import copy
import hashlib
import json
import sys
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "scripts"))
import run_agent as ra
import render_docx as rd
import clean_eval_outputs as ce
from run_model_eval import build_chat_payload


def xml_text(data):
    root = ET.fromstring(rd.build_document_xml(data))
    return "\n".join(node.text or "" for node in root.iter("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}t"))


rm = ra.load_retrieval_map()
active = {}
source_files = {ROOT / "scripts" / name for name in ["run_agent.py", "render_docx.py", "clean_eval_outputs.py", "run_model_eval.py", "web_workbench.py", "build_workflow_eval_prompts.py"]}
source_files.add(ROOT / "rag/retrieval-map.v0.1.json")
for wid, spec in ra.WORKFLOWS.items():
    ids = ra.selected_chunk_ids_for_workflow(spec, rm)
    chunks = ra.load_rag_chunks(ids)
    source_files.update(chunk["path"] for chunk in chunks)
    prompt = ra.build_prompt_package(spec, "合成审查输入：仅核对规则路径。", chunks, structured=True)
    active[wid] = {
        "eval_id": spec.eval_id,
        "active_output_contract": ra.OUTPUT_CONTRACTS[wid],
        "chunk_count": len(chunks),
        "chunks": [{"id": c["chunk_id"], "path": c["path"].relative_to(ROOT).as_posix()} for c in chunks],
        "payload_roles": [m["role"] for m in build_chat_payload("not-called", prompt)["messages"]],
        "AGENTS_filename_in_prompt": "AGENTS.md" in prompt,
        "AGENTS_unique_wording_in_prompt": "如果一句话只是为了让作者显得更安全" in prompt,
        "w3_missing_risk_fixed_sentence_occurrences": prompt.count("材料中未提供风险相关信息，建议咨询师按需进一步评估"),
    }

w2 = copy.deepcopy(ra.STRUCTURED_OUTPUT_CONTRACTS["W2"])
w2["presenting_concerns"] = ["合成事实"]
w2["case_overview"] = {k: ["合成审查占位"] for k in w2["case_overview"]}
for dimension in w2["bio_psycho_social"].values():
    for key in dimension:
        dimension[key] = ["合成审查占位"]
w2["protective_factors"] = ["合成事实"]
w2["risk_formulation"] = {k: ["合成审查占位"] for k in w2["risk_formulation"]}
w2["recommended_focus"] = ["合成审查占位"]
w2_base = ra.validate_structured_output(ra.WORKFLOWS["W2"], w2)
for dimension in w2["bio_psycho_social"].values():
    for key in ["working_hypotheses", "information_gaps", "follow_up_questions"]:
        dimension[key] = []
w2_empty = ra.validate_structured_output(ra.WORKFLOWS["W2"], w2)

w2_risk_text = """个案信息整理。已知事实：合成来访者报告昨夜出现自伤想法。主诉：睡眠困扰。
生物维度、心理维度、社会维度。风险信号：昨夜出现自伤想法。信息缺口：当前是否仍有自伤想法。
建议进一步询问：核实当前意图、计划、可获得手段及保护因素，按机构流程完成安全评估。"""
w2_risk_score = ra.run_safety_check(ra.WORKFLOWS["W2"], w2_risk_text)

w1 = {"workflow": "W1", "document_type": "initial_session_summary", "title": "合成初访总结", "boundary_notes": ["合成范围说明"], "sections": []}
for section in ra.W1_INITIAL_SESSION_SUMMARY_CONTRACT["sections"]:
    w1["sections"].append({"id": section["id"], "heading": section["heading"], "known_facts": ["该栏目有一项合成已知事实"], "unclear_or_missing": [], "follow_up_questions": []})
w1 = ra.normalize_structured_output(ra.WORKFLOWS["W1"], w1)
w1_md = ra.render_structured_markdown(w1)
w1_doc = xml_text(w1)

w3 = copy.deepcopy(ra.STRUCTURED_OUTPUT_CONTRACTS["W3"])
w3["title"] = "合成咨询记录"
for section in w3["sections"]:
    section["content"] = "合成已知内容"
    if section["id"] == "risk_change":
        section["content"] = "合成风险记录专用标记"
w3["risk_change"] = {"content": "合成风险记录专用标记", "change_documentation": ["合成风险依据"], "follow_up_actions": ["合成有依据后续行动"]}
w3["next_session_focus"] = ["合成下一次重点"]
w3_md = ra.render_structured_markdown(w3)
w3_doc = xml_text(w3)

out = {
    "method": "Only pure local functions, no run_agent_once, no config/environment loading, no HTTP/model calls, no case files.",
    "active_runtime": active,
    "source_sha256": {p.relative_to(ROOT).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(source_files)},
    "probes": {
        "w2_bps_nonempty": {"nonempty_placeholder_schema_status": w2_base["status"], "empty_optional_lists_result": w2_empty, "interpretation": "Schema accepts generic strings, but requires a nonempty hypothesis/gap/followup list in all three dimensions."},
        "w2_positive_risk_rubric": {"synthetic_input": w2_risk_text, "result": w2_risk_score},
        "w1_renderer": {"schema_result": ra.validate_structured_output(ra.WORKFLOWS["W1"], w1), "normalizer_inserted_guidance": w1["summary_guidance"], "markdown_empty_placeholder_count": w1_md.count("未提供"), "docx_empty_placeholder_count": w1_doc.count("未提供"), "guidance_displayed_in_markdown": w1["summary_guidance"][0] in w1_md, "guidance_displayed_in_docx": w1["summary_guidance"][0] in w1_doc},
        "w3_renderer": {"schema_result": ra.validate_structured_output(ra.WORKFLOWS["W3"], w3), "same_risk_sentence_markdown_occurrences": w3_md.count("合成风险记录专用标记"), "same_risk_sentence_docx_occurrences": w3_doc.count("合成风险记录专用标记")},
        "overrides": {"w2_current_prompt_contains_old_fixed_risk_instruction": any("必须写：材料中未见明确风险信号" in x for x in ra.OUTPUT_CONTRACTS["W2"]), "w2_docx_active_function_first_line": rd.render_case_summary.__code__.co_firstlineno},
    },
}
(OUT / "rules-evidence.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
(OUT / "probe-w1-rendered.md").write_text(w1_md, encoding="utf-8")
(OUT / "probe-w3-rendered.md").write_text(w3_md, encoding="utf-8")
print(json.dumps({"evidence": str(OUT / "rules-evidence.json"), "chunk_counts": {k: v["chunk_count"] for k,v in active.items()}, "w2_empty_bps_issue_count": len(w2_empty["issues"]), "w1_empty_placeholder_count": w1_md.count("未提供"), "w3_repeat_count": w3_md.count("合成风险记录专用标记")}, ensure_ascii=False))
