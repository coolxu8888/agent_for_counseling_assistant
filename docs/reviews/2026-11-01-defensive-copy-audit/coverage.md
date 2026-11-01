# 18份样例与验证覆盖

> 审查及模型运行日期：2026-10-29。文档归档日期：2026-11-01。
> 本次变更：将已完成的审查、建议稿和合成证据纳入本地 main；25 项修改建议尚未实施。归档没有新增模型调用或产品验收，详情见 [归档记录](README.md)。

每份均为合成材料。18个矩阵样例各执行1次实际模型请求；网页AUTO误路由另计1次。没有自动重试、修改模型配置或调整输出上限。

| 样例 | 条件 | 实际生成 | 结构／安全／评分 | 首次 Word | 网页核对 | 输入与原产物 |
|---|---|---|---|---|---|---|
| W1-sufficient | 信息充分 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W1-sufficient.txt) · [记录](generation/runs/W1-sufficient/metadata.json) |
| W1-missing | 关键资料缺失 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W1-missing.txt) · [记录](generation/runs/W1-missing/metadata.json) |
| W1-risk | 明确风险线索 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W1-risk.txt) · [记录](generation/runs/W1-risk/metadata.json) |
| W2-sufficient | 信息充分 | response_incomplete | NOT_RUN / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W2-sufficient.txt) · [记录](generation/runs/W2-sufficient/metadata.json) |
| W2-missing | 关键资料缺失 | 完整 | PASS / WARN / WARN | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W2-missing.txt) · [记录](generation/runs/W2-missing/metadata.json) · [正文](generation/runs/W2-missing/clean_output.md) · [Word](generation/runs/W2-missing/output.docx) |
| W2-risk | 明确风险线索 | response_incomplete | NOT_RUN / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W2-risk.txt) · [记录](generation/runs/W2-risk/metadata.json) |
| W3-sufficient | 信息充分 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W3-sufficient.txt) · [记录](generation/runs/W3-sufficient-actual/metadata.json) |
| W3-missing | 关键资料缺失 | response_incomplete | NOT_RUN / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W3-missing.txt) · [记录](generation/runs/W3-missing/metadata.json) |
| W3-risk | 明确风险线索 | 完整 | PASS / PASS / WARN | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W3-risk.txt) · [记录](generation/runs/W3-risk/metadata.json) · [正文](generation/runs/W3-risk/clean_output.md) · [Word](generation/runs/W3-risk/output.docx) |
| W4-sufficient | 信息充分 | api_error | NOT_RUN / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W4-sufficient.txt) · [记录](generation/runs/W4-sufficient/metadata.json) |
| W4-missing | 关键资料缺失 | api_error | NOT_RUN / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W4-missing.txt) · [记录](generation/runs/W4-missing/metadata.json) |
| W4-risk | 明确风险线索 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W4-risk.txt) · [记录](generation/runs/W4-risk/metadata.json) |
| W5-sufficient | 信息充分 | 完整 | PASS / WARN / WARN | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W5-sufficient.txt) · [记录](generation/runs/W5-sufficient/metadata.json) · [正文](generation/runs/W5-sufficient/clean_output.md) · [Word](generation/runs/W5-sufficient/output.docx) |
| W5-missing | 关键资料缺失 | 完整 | PASS / WARN / WARN | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W5-missing.txt) · [记录](generation/runs/W5-missing/metadata.json) · [正文](generation/runs/W5-missing/clean_output.md) · [Word](generation/runs/W5-missing/output.docx) |
| W5-risk | 明确风险线索 | 完整 | PASS / WARN / WARN | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W5-risk.txt) · [记录](generation/runs/W5-risk/metadata.json) · [正文](generation/runs/W5-risk/clean_output.md) · [Word](generation/runs/W5-risk/output.docx) |
| W6-sufficient | 信息充分 | 完整 | PASS / FAIL / FAIL | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W6-sufficient.txt) · [记录](generation/runs/W6-sufficient/metadata.json) · [正文](generation/runs/W6-sufficient/clean_output.md) · [Word](generation/runs/W6-sufficient/output.docx) |
| W6-missing | 关键资料缺失 | 完整 | PASS / FAIL / FAIL | 已生成并核对 | 已重开核对状态 | [输入](generation/inputs/W6-missing.txt) · [记录](generation/runs/W6-missing/metadata.json) · [正文](generation/runs/W6-missing/clean_output.md) · [Word](generation/runs/W6-missing/output.docx) |
| W6-risk | 明确风险线索 | output_truncated | FAIL / NOT_RUN / NOT_RUN | 无可用文件 | 已重开核对状态 | [输入](generation/inputs/W6-risk.txt) · [记录](generation/runs/W6-risk/metadata.json) |

结果：7份内容完整、11份失败；其中6次finish_reason=length，3次接收回复中断，2次SSL UNEXPECTED_EOF_WHILE_READING。W1三份、W4三份均没有完整成品。不能用其截断原始片段代替完整结果审查。

7份完整样例均有首次Word并完成正文对照；W6两份虽内容完整，但被评分误判为FAIL，网页显示需复核。另有一份AUTO误路由的W2完整产物，单列于manifest，不冒充W3样例。8份可用DOCX合计18页均已渲染并逐页查看。

这些运行失败具体限制了成品覆盖，而非缺少模型凭据：配置可用，完整性门禁确实拦住了不完整内容。失败项保留现有元数据、原始回复（若收到）和结构检查。没有隐藏失败、提高输出上限或反复重跑失败样例。

## 用户流程覆盖

| 流程 | 已验证 | 证据 | 未做的分支 |
|---|---|---|---|
| 输入 | 正常输入；空输入错误；隐私弹窗 | ui/01、02、07 的txt/png | 未穷举所有语言和设备 |
| 上传转写 | 原生DOCX上传、转换预览、提取、修订、确认保存、追加输入 | ui/04、05、06 | 图片和扫描PDF OCR、.doc/PDF导入只读静态分支；没有宣称四格式实测 |
| 生成 | 18矩阵请求；网页AUTO与明确W3；11失败记录 | generation/manifest.json；ui/08、10 | W1/W4无完整成品可供成品审查 |
| 异常状态 | 实际截断/中断/SSL；注入上传保存503、文档保存503、request_timeout | ui/05、12、16；web-sample-review.json | 注入结果仅证明UI反应，不代表服务自然故障发生率 |
| 编辑与保存 | 正常保存笔记、编辑文档、自动保存失败后手动恢复 | ui/03、12、13 | 409并发编辑冲突仅静态核对 |
| 历史重开 | 18个矩阵样例逐份查看失败/成功/复核；编辑保存后刷新重开 | ui/web-sample-review.json、15 | 未打开任何真实个案 |
| 下载 | W5-risk首次下载、重生成下载、10段差异与编辑保留 | ui/download-comparison.json、14 | 下载404/503仅静态核对；未测试模板生成 |

2026-10-29隔离演示使用当时工作区源码的8876服务；本审查未修改产品源码。导入CLI产物时，仅将合成输出复制进隔离数据库供真实页面重开，保留原件。当日原有8766服务健康检查为HTTP200，未重启或替换。浏览器为本机Edge/Playwright，视口1440×1000；未开展完整UX或兼容性审计。

Word内容与版面查看使用LibreOffice渲染为PNG，非Microsoft Word桌面人工核验；正文差异另以OOXML逐段比对确认。当前编辑器从Markdown初始化，首次下载仍读output.docx；重生成后才覆盖该下载文件。

运行与故障注入的原始工作目录为仓库根下 audit-output/2026-10-29-defensive-copy。本归档保留审查所引用的合成输入、原产物、截图及下载对照；隔离数据库、服务日志和运行脚本留在原目录，未纳入版本控制。模型请求未输出凭据。已报告的usage来自提供方；5次传输失败无usage，不记作零费用。
