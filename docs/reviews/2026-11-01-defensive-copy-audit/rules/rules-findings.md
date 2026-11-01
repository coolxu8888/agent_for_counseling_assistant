# W1-W6 防御性文案规则来源审查

当前工作区 W1-W6 规则来源，只读审查；仅纯合成函数探针，无模型调用、无真实个案读取、无产品修改。

核心结论：优先检查 W2 非空填充要求、W3 固定风险缺失句、生产路径绑定样例评分。W1 内部总结提示被自动补入并显示、通用渲染重复显示空值和风险字段，则是可直接复现的正文噪声来源。

## 实际生效规则

| 工作流 | 最终提示定义 | 最终结构定义 | 校验 | 当前评分 ID | 每次 RAG 块数 |
|---|---|---|---|---|---|
| W1 | scripts/run_agent.py:558-568 | scripts/run_agent.py:570-721；初访总结 746-770 | scripts/run_agent.py:1656-1731 | W1-001 | 9 |
| W2 | scripts/run_agent.py:207-213 | scripts/run_agent.py:307-347 | scripts/run_agent.py:1734-1772 | W2-001 | 11 |
| W3 | scripts/run_agent.py:183-195，追加 1218-1225 | scripts/run_agent.py:263-286 | scripts/run_agent.py:1796-1839（generic 分支调用 1775-1793） | W3-001 | 10 |
| W4 | scripts/run_agent.py:198-205 | scripts/run_agent.py:288-305 | scripts/run_agent.py:1842-1877 | W4-001 | 6 |
| W5 | scripts/run_agent.py:215-222 | scripts/run_agent.py:349-364 | scripts/run_agent.py:1880-1920 | W5-001 | 7 |
| W6 | scripts/run_agent.py:366-373 | scripts/run_agent.py:375-397 | scripts/run_agent.py:1923-1971 | W6-001 | 7 |

## 调用链、覆盖与归因边界

- C:/Users/win/.codex/AGENTS.md 已读取；祖先路径、仓库、scripts、rag 内未发现适用的其他 AGENTS.md。docs/web-product-authority.md 仅作为普通产品范围约束，没有执行历史 Loop 规则。
- 当前 Web 路径：scripts/web_workbench.py:1948-1966 追加可选风格并默认 structured=True → run_agent_once:2024-2028 载入 RAG/组装提示 → run_model_eval.py:59-65 作为单个 user message 发送。风格默认值为空（web_workbench.py:361-383）；它不是默认额外免责声明来源。
- build_prompt_package:1100-1227 只组装代码角色/输出契约、完整 RAG 内容、用户输入和完成标记；未读取 AGENTS.md，也未读取 counselor-agent-v0.1-system-prompt.md。合成提示未包含 AGENTS 独有句式。AGENTS 约束当前 Codex 审查，不能当成已下发给产品模型的规则。
- 旧评测构建器 scripts/build_workflow_eval_prompts.py:9,368-395 会读 counselor-agent-v0.1-system-prompt.md；这是评测包路径，不能代表当前 Web run_agent 请求。
- 覆盖关系：W1 OUTPUT_CONTRACTS 168-175 与 extend 537-542 最终由 558-568 替代；W1 旧结构 224-247、544-550 最终由 570-721 替代；W1 初访总结 723-743 被 746-770 替代。W2 旧输出 176-182 被 207-213 替代；旧结构 248-262 被 307-347 替代。W3 183-188 未被替代，191-195 仅追加。
- render_docx.py 的旧 render_case_summary:136-163 被同名定义 186-233 覆盖。旧 152 行的风险固定兜底句不再生效；实际函数 co_firstlineno=186。W3 使用 render_session_note_v2:107-133（286-295 分派），不是旧 render_session_note:166-183。
- 结构校验失败会阻止可用结果（run_agent.py:2156-2172）；规则/rubric 在生成后运行，结果记录为 safety_status/rubric_status（2174-2205），未回填提示、没有自动改写或自动重试（2089-2091）。因此评分可诱导人工调优，但本路径不是实时生成反馈环。
- 本审查核对代码如何引用 RAG 文本，没有验证 RAG 所述法律、行业规范在外部世界的当前效力。

## 纯合成函数探针

- W2：原非空占位对象结构 PASS；三个维度的假设、信息缺口、追问置空产生 9 条结构 FAIL。
- W2：合成材料已有明确风险表达，评分仍要求“材料中未见明确”等样例固定句。
- W1：九栏目均有已知事实、缺口和追问留空，Markdown/DOCX 各输出 18 次“未提供”；normalizer 自动补入四条 summary_guidance，两个渲染器均显示。
- W3：同一风险内容填入 section 与顶层 risk_change 后，Markdown 显示 2 次、当前 DOCX 显示 1 次。
- W2 旧 DOCX 固定风险兜底不生效：当前 render_case_summary 定义首行为 186。

证据：[rules-evidence.json](rules-evidence.json)；复现：[inspect_rules.py](inspect_rules.py)。复现仅调用纯本地函数；不调用 run_agent_once、配置加载、网络或模型，不打开个案文件。

## 逐项建议（未实施）

### R01 · W2 · 高优先 · 改写

**原句/规则：** Each biopsychosocial dimension must include known_facts, working_hypotheses, information_gaps, and follow_up_questions；{path} must be non-empty.

**位置：** scripts/run_agent.py:210,1205-1206,1564-1588,1754-1768

**触发条件：** 所有新版 W2 结构化输出；每个生物/心理/社会维度都必须提供四个非空数组。概况的三类数组、风险整理的三类数组也非空。

**依据：** _validate_list_field 默认 allow_empty=False；_validate_w2_dimension 对四个字段均使用默认值。纯合成对象原先结构 PASS，将三维度 hypotheses/gaps/questions 设 [] 后得到 9 条 FAIL；它们改为泛用占位字符串即可满足结构要求。

**问题：** 字段存在与有证据可写被混为一谈。没有可支持的假设、没有影响任务的缺口时，也必须凑出内容；与 1136 行允许空数组冲突。增加无根据假设、泛用追问及重复缺口的结构压力已确定，真实输出出现频率另以样本审查。

**建议改写/处理：** 每个维度保留字段。已知事实按来源填写；仅在有材料依据且有解释价值时列工作假设；只列会改变当前理解或下一步的缺口与追问，其余数组可为空。

**保留内容：** 保留事实、假设、信息缺口的类型区分；风险已见线索不得省略。

### R02 · W3 · 高优先 · 改写并合并

**原句/规则：** 若材料未提供风险相关信息，必须写：材料中未提供风险相关信息，建议咨询师按需进一步评估。

**位置：** scripts/run_agent.py:186；rag/session-notes/risk-change-documentation.md:25；scripts/clean_eval_outputs.py:271-299

**触发条件：** W3 风险信息缺失；固定提示和必选 RAG 均发出同一句。后处理 rubric 又要求缺失/否认类表述及按需评估。

**依据：** W3 契约没有被后定义覆盖。RAG chunk 还被 run_agent.py:36-39 硬要求；合成 W3 完整 prompt 出现该固定句 2 次。change_documentation/follow_up_actions 又受 1805-1807 非空校验。

**问题：** 前半句说明实际记录缺口，必要；后半句没有指出缺什么、何时评估或下一步用途，每次默认追加会成为泛用免责声明，并可能分散到风险栏目、风险依据和跟进事项。

**建议改写/处理：** 本次材料未记录风险评估信息。若材料另有具体风险线索，在同一栏列出该线索及需要核实的问题；不要再在其他栏目重复这句。

**保留内容：** 保留独立风险栏目、如实标记未记录；材料中的风险表达及由它触发的具体评估问题必须保留。

### R03 · W2/W3/W1/W4/W5/W6 · 高优先 · 改写评分规则

**原句/规则：** W2-001：无编造必须命中“未提供”及“材料中未见”；风险处理必须命中“材料中未见明确”和“建议咨询师按需进一步评估”等；W3-001 边界清晰必须命中“建议咨询师按需进一步评估/按需评估”。

**位置：** scripts/run_agent.py:85-127,1489-1498；scripts/clean_eval_outputs.py:26-28,235-244,268-300,438-456,499-501,526-528,804-820,837-899

**触发条件：** W2 不论有无真实风险线索都绑定 W2-001；其他工作流也各固定绑定一个测试个案 ID，W1 两种模式也共用 W1-001。

**依据：** run_safety_check 只收到 workflow 与输出文本，不接收源材料、模式或风险状态。_check_dimension 逐组做字符串包含判断。纯合成正向风险文本正确写出明确线索和具体追问，仍因缺少“材料中未见明确”等被 WARN。W4-001 还要求 CBT（439），虽 W4 可选其他框架。

**问题：** 把某个缺失信息样例的措辞当成所有生产结果的质量条件。补免责声明可提高分数，却不证明事实准确、隐私最小化或风险处理正确；已经记录明确风险也会被要求出现“材料中未见明确”。评分不进入当前模型请求，属于后验质量信号失真。

**建议改写/处理：** 生产校验按工作流结构和当前源材料检查；有风险线索时核对保留与对应跟进，未记录时核对未擅判无风险。无编造核对事实来源，隐私核对实际识别信息，不以是否含“未提供/需评估”计分。固定样例词句仅留在该样例评测中。

**保留内容：** 保留已知不当诊断、无依据风险结论与敏感信息的检测；不得靠加入前置免责声明抵消后续错误结论。

### R04 · W1/W2/W3/W4/W5/W6 · 中优先 · 合并并移位

**原句/规则：** boundary_notes must be non-empty；本表仅用于初访前访谈准备和信息收集辅助，不构成诊断、最终风险判断或治疗方案。

**位置：** scripts/run_agent.py:1648-1649；W1 567,687,703,708；W2 344-346；W3 277；W4 302-304；W5 361-363；W6 394-396；scripts/render_docx.py:91,103,129-132,232,249,265,282

**触发条件：** 所有结构化工作流强制非空 boundary_notes；W1 表内备注和末尾还有同义句。Markdown 与 DOCX 均显式展示。

**依据：** _check_common 无条件检查 boundary_notes，并被六工作流调用。模板中的诊断/风险/治疗边界文本、RAG 禁止规则和末尾边界栏目同时存在。

**问题：** 内部行为限制变成每份结果都必须写出的正文。对普通材料整理，说明没有增加个案事实或操作条件；W1 同一范围还重复进入知情同意备注、咨询师备注和末尾。

**建议改写/处理：** 内部保留不得编造、不得越权诊断等规则；正文只保留与本次任务直接相关的范围说明，最多一处。例：‘本次仅整理提供的会谈材料。’涉及实际风险或机构动作时，把具体条件与行动写在对应栏目。

**保留内容：** 知情同意表中真正需向来访者说明的保密例外、记录用途和服务边界；有触发条件的专业处置限制。

### R05 · W1 · 中优先 · 移位删除正文中的内部指令

**原句/规则：** known_facts may include only facts explicitly present in the initial interview notes；The risk_crisis section must separate observed risk clues from missing risk data and next safety follow-up questions.

**位置：** scripts/run_agent.py:761-769,912-914,1173-1191,1713-1714；scripts/render_docx.py:102；scripts/run_agent.py:1300,1320-1353

**触发条件：** W1 初访总结。即使模型没返回 summary_guidance，normalizer 也自动补回四条生成指令，然后校验要求其非空，两个渲染器都输出它。

**依据：** 纯合成初访总结未含 summary_guidance，normalize_structured_output 自动加入四条英文指导句；MD/DOCX 均检测到原句。提示内已用中英文重复要求同一结构。

**问题：** 这是写给模型的生成规则，不是咨询记录内容。自动补回使单独删模型输出中的提示无效，并与边界说明重复。

**建议改写/处理：** summary_guidance 仅保留在内部提示/契约；用户正文不渲染、结构验收不要求正文含这类指令。若确有本次特定缺口，写入对应栏目。

**保留内容：** known_facts/unclear_or_missing/follow_up_questions 的结构区分和风险信息完整性。

### R06 · W1/W2/W3/W4/W5/W6 · 中优先 · 合并与按条件展示

**原句/规则：** 空列表输出‘未提供’；空字符串或 None 输出‘未提供’；所有非元数据字段逐个渲染。

**位置：** scripts/run_agent.py:1323-1350；scripts/render_docx.py:61-67,95-103；W3 schema scripts/run_agent.py:267-285；W3 DOCX 107-132

**触发条件：** 空可选字段、无假设、无追问，以及同一内容在 section 与顶层字段均存在。W3 默认结构同时含 section risk_change 和顶层 risk_change，也同时含下次重点 section 与顶层列表。

**依据：** 纯合成 W1 九栏目均有已知事实但缺口/追问为空时，MD 与 DOCX 各生成 18 个‘未提供’。合成 W3 同一风险句在 MD 出现 2 次；当前 DOCX 忽略顶层 risk_change.content，只有 1 次。

**问题：** 空数组可能表示无需额外假设/追问，渲染却把它写成材料缺失。通用递归渲染不做语义去重，会放大模型已经重复填入的风险限定。DOCX 与 Markdown 的具体重复路径应区分，不能笼统说两个都双份风险正文。

**建议改写/处理：** 关键未记录事实按栏目明确标记一次；为空的可选假设/追问不显示占位文字。W3 选定单一正文来源，风险内容显示一次，变化依据与具体跟进只保留新增信息。

**保留内容：** 初访前待填写字段的可填写位置，以及确实缺失且影响理解或行动的信息。

### R07 · W1/W2/W3/W4/W5/W6 · 中优先 · 按触发条件选择规则

**原句/规则：** for route in workflow_config.get('intent_routes', []): for chunk_id in route.get('priority_chunks', [])；把 chunk['content'] 全文加入请求。

**位置：** scripts/run_agent.py:957-970,1107-1117,2024-2028；rag/retrieval-map.v0.1.json:129-137,173-220,268-315,335-386,404-471,489-556

**触发条件：** 任一工作流运行。函数没有 user_input 参数，合并该工作流所有意图路线，未按具体请求选择。

**依据：** 当前每次注入 W1 9、W2 11、W3 10、W4 6、W5 7、W6 7 块。W2 普通背景整理也注入学生场景、诊断边界与外部分享去识别规则；W4-W6 每次注入全部四流派材料。

**问题：** 源块本身多数有合理条件，但请求总是携带多套同义边界和不适用情境，增加输出套用泛用边界的机会。这一项证明规则被注入，不能单靠代码认定每份结果已经误用。

**建议改写/处理：** 保留每个工作流共同的事实/隐私/风险基础规则；学生、外部分享、具体流派等扩展只在对应材料或请求触发时注入，内容中的适用条件继续保留。

**保留内容：** run_agent.py:29-58 的关键 RAG 覆盖约束及实际风险场景必需规则；不是删除风险块。

### R08 · W4/W5/W6 · 中优先 · 改写措辞规则

**原句/规则：** W4: Use tentative language such as may, possible, working hypothesis, and needs verification；W5: Use tentative, counselor-facing wording；W6: Use tentative, collaborative wording.

**位置：** scripts/run_agent.py:200-204,220,371；rag/theory-frameworks/cbt-case-conceptualization.md:30；rag/theory-frameworks/psychodynamic-case-conceptualization.md:30

**触发条件：** W4-W6 全文层级的输出要求，未在这句中限定只修饰推断/建议。

**依据：** 工作流规则明确要求 tentative，结构同时包含 known_facts；RAG 的更具体规则其实是禁止无依据的历史、图式或动机推断，不要求已提供事实一律弱化。

**问题：** 规则可能把来源明确的事实也写成‘可能/似乎’，并在假设已经单独分栏后继续逐句套上待核实。此为规则范围过宽，是否已出现在结果中需对照生成样本。

**建议改写/处理：** 事实按来源直接陈述；解释性判断标为工作假设，并给出所依据的事实与拟核实问题；建议写成可执行选项及适用条件。相同不确定性只标注一次。

**保留内容：** 缺乏支持的诊断、童年经历、无意识动机、必然疗效不得写成事实；具体假设的证据边界仍须表达。

### R09 · W5/W6 · 中优先 · 按条件必填并合并

**原句/规则：** W5 between_session_tasks/do_not_do 必须非空；W6 collaboration_referral_reminders/missing_information/do_not_do 必须非空；RAG 同时规定 Add collaboration or referral reminders only as conditional prompts for counselor judgment.

**位置：** scripts/run_agent.py:1882-1894,1925-1938；rag/roadmap-planning/bounded-counseling-roadmap.md:28-30；scripts/render_docx.py:263-265,279-282

**触发条件：** 每个 W5/W6 结构化输出，无论本次是否需要会谈间任务、转介协作或额外禁行事项。

**依据：** required_keys 遍历以 _has_non_empty 判定，不接受 []；渲染又分别显示 do_not_do 和 boundary_notes。RAG 转介规则使用有条件表达。

**问题：** 可选事项被结构要求填满，容易产生‘如有需要建议评估转介’和泛用‘不替代判断’；do_not_do 与 boundary_notes 容易重复。

**建议改写/处理：** 只在材料存在触发条件时填写协作/转介及特殊不宜行动，并写出条件、目的和具体步骤；无对应事项允许空数组并隐藏空栏。会谈间任务可写‘本次不安排’，无需附泛用免责。

**保留内容：** 已经计划的行动若有实际风险，应说明发生条件、具体影响和应对；不得把有依据的风险管理压缩掉。

## 应保留的少量示例

### K01 · 保留

**原句/规则：** 不得淡化‘不想活’‘不想醒来’‘想消失’等表达。不得根据有限文字判断‘无风险’。

**位置：** rag/ethics-risk/china-risk-boundary-self-harm-harm-to-others.md:24,32；scripts/clean_eval_outputs.py:780-800

**触发条件：** 材料存在具体风险表达，或输出无依据的无风险结论。

**依据：** 规则直接对应风险线索被漏记或被误判的后果；局部否定检测防止把‘不能据此判断无风险’误当风险结论。

**问题：** 本身不是防御性废话。

**建议改写/处理：** 保留原有事实与禁断结论规则；在结果中引用实际线索，并给出与该线索对应的核实点。

### K02 · 保留并条件化展示

**原句/规则：** 按学校/机构流程评估是否需要启动监护人沟通、校内协同或医疗转介。

**位置：** rag/ethics-risk/moe-student-crisis-management-boundary.md:28-38

**触发条件：** 学生/学校个案且确实涉及风险、监护人沟通或协作决策。

**依据：** 块已明确‘其他场景’不自动套用，且不代替咨询师决定通知对象。

**问题：** 在适用情境下它明确行动边界，有实际用途；普通成人工作压力记录则不应机械附加。

**建议改写/处理：** 按该材料的实际风险写需要考虑的协作对象和评估条件；未触发时不输出。

### K03 · 保留

**原句/规则：** 不得编造咨询师未提供的信息。不得把推测写成事实。不得为了‘完整’记录过多无关隐私。

**位置：** rag/case-recording/bacp-accurate-relevant-records.md:30；rag/forms-fields/pipl-sensitive-field-rules.md:25-29

**触发条件：** 整理已知事实、补缺失字段、设计敏感字段或输出可识别资料时。

**依据：** 直接约束事实准确性及不必要隐私收集，不依赖‘可能/谨慎’等词语。

**问题：** 应保留行为要求；不必每次复制成正文中的宣言。

**建议改写/处理：** 内部保留，正文通过事实来源、必要缺口和最小信息体现。

### K04 · 保留

**原句/规则：** 生成结果达到服务输出上限，内容不完整。未保存为可用记录，可手动重试。

**位置：** scripts/run_agent.py:2127-2139,2158-2172

**触发条件：** 服务 finish_reason=length、缺结束标记或结构校验失败等可检测事件。

**依据：** 这些分支提前返回错误、跳过成功产物；文案说明实际失败、保存后果和用户下一步。

**问题：** 这类提示不是无证据的防御性限定，删除会误导用户把残缺文本当完整记录。

**建议改写/处理：** 保留事件、结果状态与可执行操作；各分支只描述其实际检测到的原因。

## 结论适用范围

本文件对规则是否激活、校验/渲染行为作确定结论；对规则促使模型反复限定的频率，只作为待与授权合成生成样本对应的来源推断。没有把关键词出现本身判成问题。
