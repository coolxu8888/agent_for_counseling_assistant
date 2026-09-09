# Web 分工 D 交接：个案进展时间线设计

日期：2026-09-09
任务：D（实际个案进展设计；本阶段只设计）
基线：`16d476d186de1d0ce55e7232f00e6ddc08cc79e1`

## 已完成

- 新增 [个案实际会谈进展时间线设计](../superpowers/specs/2026-09-09-case-progress-timeline-design.md)。
- 基于现有 `cases`、`run_artifacts`、`audit_logs`、运行目录 artifact 和 W3/W1/W6 结构定义来源资格与逻辑字段。
- 选定“持久化、来源锚定的 AI 候选 + 人工复核”方向；事实、AI 推断、未来 W6 方案三类明确分离。
- 覆盖改善、停滞、反复、证据不足四类合成例子；定义排序、修正、revision、部分/全部来源删除、个案删除和跨账号拒绝行为。
- 提供文本界面示意和 16 个 Given/When/Then 验收场景。
- 列出三个会改变实现合同、需协调任务决定的问题：候选生成触发、会谈日期字段、最后来源删除后的已确认派生记录保留。

## 文件与所有权

本提交只包含本任务所有的两个文件：

- `docs/superpowers/specs/2026-09-09-case-progress-timeline-design.md`
- `docs/handoffs/web-task-D.md`

没有修改权威方案、分工文件、`workflow-completion.json`、`web-workbench/` 或 `scripts/`。

## 实测命令与结果

在本 worktree 使用合成文档检查，没有导入 `web_workbench`，没有读取主检出目录 `.env`、真实个案或运行产物，也没有真实模型调用。

```powershell
git status --short --branch
```

结果：基线检查时为干净的独立 worktree，处于 detached HEAD，HEAD 已是 `16d476d`；本任务没有从旧 W1–W6 分支开始。

```powershell
git diff --check
```

结果：通过，无空白错误。

```powershell
rg -n "改善|停滞|反复|证据不足|Given|When|Then|future_plan|source_ref|W6" docs/superpowers/specs/2026-09-09-case-progress-timeline-design.md
```

结果：通过；四类状态、来源字段、W6 边界和 Given/When/Then 场景均可检索到。

没有运行全量 Python/浏览器测试：本阶段没有业务代码或测试代码变更，全量测试不会增加对设计合同的证据。

## 未接通依赖与下一步

- C 尚未发布服务合同；时间线实现需要不透明 `source_ref`、section locator、按 case/owner 的读取和删除清理行为。
- A 尚未接入最终聊天式工作台；本文示意不是已交付 UI。
- B 的当前 Word revision 尚未定义如何与历史 W3 证据关联；本文暂不把编辑状态当作新证据。
- E 需在 A/B/C 集成后用合成夹具执行第 11 节场景。
- 本阶段不实施、不启动自动 W3 + W5、不部署、不 push、不合并 main；完成交接后等待协调任务明确安排。
