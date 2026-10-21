const DEFAULT_WORKSPACE_POLICY = Object.freeze({
  max_upload_bytes: 10 * 1024 * 1024,
  retention_days: null,
  reset_enabled: true,
});

const state = {
  workflow: "AUTO",
  runId: null,
  structuredOutput: null,
  lastRunData: null,
  templateSlots: [],
  demoCatalog: null,
  user: null,
  locale: "zh-CN",
  workspaceGovernance: null,
  authConfig: { signup_enabled: false, invite_required: false },
  authMode: "login",
  caseId: "",
  caseDetail: null,
  selectedTemplateRef: "",
  selectedTemplateLabel: "",
  workspacePolicy: { ...DEFAULT_WORKSPACE_POLICY },
  deploymentReadiness: null,
  conversation: [],
  pendingRun: false,
  lastRequest: null,
  documentArtifactKey: "",
  documentPanelClosed: false,
  documentEditor: null,
  documentRunId: "",
  documentCaseId: "",
  documentLoadSequence: 0,
  documentLoadController: null,
  documentLoading: false,
  documentConflict: null,
  documentDownloadUrl: "",
  demoCredentialsVisible: null,
  savedRunLoadSequence: 0,
  savedRunLoadController: null,
  runRequestSequence: 0,
  runRequestController: null,
  continuationController: null,
  continuationRequestSerial: 0,
  accountGeneration: 0,
  caseGeneration: 0,
  caseListLoadSequence: 0,
  caseListLoadController: null,
  caseDetailLoadSequence: 0,
  caseDetailLoadController: null,
  demoLoadSequence: 0,
  demoLoadController: null,
  governanceLoadSequence: 0,
  governanceLoadController: null,
  ocrRequestSequence: 0,
  ocrRequestController: null,
  ocrDraft: null,
  ocrOpenedText: "",
  ocrOpenedAppended: false,
  ocrComposerCaseId: "",
  ocrComposerDrafts: new Map(),
  deletedCaseIds: new Set(),
};

const FALLBACK_DEMO_CATALOG = {
  scenarios: [
    {
      id: "case-family-boundary",
      title: "Recommended demo: W2 case background",
      workflow: "W2",
      summary: "A de-identified biopsychosocial case background request focused on family pressure, protective factors, and uncertainty.",
      input:
        "请整理个案信息。来访者 24 岁，刚入职，最近半年经常因父母催婚和工作绩效焦虑失眠，上周和父亲争执后独自喝了很多酒，但否认自伤想法。已进行过两次校外咨询，目前最困扰的是情绪波动、注意力下降和回避与家人沟通。请区分已知事实、推测和待补充信息。",
      output_style: "supervision_summary",
    },
    {
      id: "intake_sleep-stress",
      title: "W1 Demo: Initial interview prep",
      workflow: "W1",
      summary: "A de-identified intake request with sleep issues, family stress, and a mild risk prompt.",
      input:
        "请帮我生成初访信息收集表。来访者为大学女生，近两周因保研压力睡眠变差，和室友关系紧张，偶尔说“想消失一下”，但没有计划，也愿意继续上课。咨询师希望准备首访提问提纲，并单独标出需要进一步核实的风险与保护因素。",
      output_style: "professional_concise",
    },
    {
      id: "initial-interview-material-to-bps-background",
      title: "W2 Demo: Intake material to BPS background",
      workflow: "W2",
      summary: "A boundary case where completed first-interview material should be reorganized into a supervision-oriented BPS background rather than kept in the fixed W1 summary template.",
      input:
        "These are completed first interview notes. Organize them into a BPS case background for supervision, keep known facts, working hypotheses, protective factors, and risk follow-up questions visible, and do not keep the fixed initial interview summary template.",
      output_style: "supervision_summary",
    },
    {
      id: "chinese-intake-material-to-bps-background",
      title: "W2 Demo: Chinese intake material to BPS background",
      workflow: "W2",
      summary: "A Chinese-heavy boundary case where first-interview material should be rewritten into a supervision-oriented BPS case background instead of staying in the fixed W1 summary template.",
      input:
        "把这份首访材料改写成督导讨论用的个案背景，按BPS整理已知事实、信息缺口、保护因素和风险追问，而不是固定初访总结模板。",
      output_style: "supervision_summary",
    },
    {
      id: "loose-intake-summary-negation-to-bps-background",
      title: "W2 Demo: Loose intake-summary negation",
      workflow: "W2",
      summary: "A looser W1-vs-W2 boundary where completed intake notes should become a supervision BPS background instead of staying in the usual initial interview summary format.",
      input:
        "Use these completed intake notes to build a supervision case background with BPS, known facts, protective factors, and risk follow-up questions. Do not keep it as the usual initial interview summary.",
      output_style: "supervision_summary",
    },
    {
      id: "chinese-loose-intake-summary-negation-to-bps-background",
      title: "W2 Demo: Chinese loose intake-summary negation",
      workflow: "W2",
      summary: "A Chinese-heavy loose-negation boundary where completed intake material should become a supervision BPS background instead of staying in the usual initial interview summary.",
      input:
        "请把这份已完成的首访材料整理成督导讨论用的个案背景，按BPS梳理已知事实、信息缺口、保护因素和风险追问，不要还是按常规初访总结。",
      output_style: "supervision_summary",
    },
    {
      id: "regular-intake-summary-negation-to-bps-background",
      title: "W2 Demo: Regular intake-summary negation",
      workflow: "W2",
      summary: "A supervision boundary where completed intake materials should become a BPS case background instead of staying in the regular initial interview summary.",
      input:
        "Please organize these completed intake materials into a BPS supervision case background with confidentiality limits, risk follow-up questions, and protective factors; this is for case discussion, not the regular initial interview summary.",
      output_style: "supervision_summary",
    },
    {
      id: "standard-risk-block-negation-to-bps-background",
      title: "W2 Demo: Standard risk-block negation",
      workflow: "W2",
      summary: "A mixed-risk boundary where completed first-interview material should become a supervision BPS background instead of staying in the standard intake-summary risk block.",
      input:
        "Use completed first interview material to write a supervision case background with protective factors and risk follow-up questions, not the standard initial interview summary risk block.",
      output_style: "supervision_summary",
    },
    {
      id: "bilingual-risk-block-negation-to-bps-background",
      title: "W2 Demo: Bilingual risk-block negation",
      workflow: "W2",
      summary: "A bilingual mixed-risk boundary where completed first-interview material should become a supervision case background instead of going back into the standard intake-summary risk block.",
      input:
        "请把已完成的首访材料整理成督导 case background，保留 protective factors 和 risk follow-up questions，不要把它放回 standard initial interview summary risk block。",
      output_style: "supervision_summary",
    },
    {
      id: "session-sleep-communication",
      title: "W3 Demo: Session note",
      workflow: "W3",
      summary: "A de-identified session note request with clear theme, intervention focus, and risk boundary.",
      input:
        "来访者表示最近一周入睡困难，和母亲沟通后感到委屈，否认自伤自杀计划。本次主要讨论情绪识别与下次沟通准备。请生成本次咨询记录，并保留需要后续补充的信息。",
      output_style: "institutional_record",
    },
    {
      id: "session-dap-risk-change",
      title: "W3 Demo: DAP risk update",
      workflow: "W3",
      summary: "A de-identified DAP record request that emphasizes bounded risk-change documentation and counselor follow-up actions.",
      input:
        "请根据以下去识别化会谈笔记写一份 DAP 咨询记录：来访者说与上周相比惊恐下降了一些，但仍担心明天的工作汇报会出错。她否认当前有自杀计划或意图，但上周提过“有时想消失一下”。本次咨询中，咨询师回顾了风险变化，确认她今晚会联系一位朋友，并说明如果自杀想法加重需要及时回访。请把风险变化记录写清楚，但保持边界和谨慎表达。",
      output_style: "institutional_record",
    },
    {
      id: "session-birp-risk-change",
      title: "W3 Demo: BIRP record",
      workflow: "W3",
      summary: "A de-identified BIRP record request with mixed-language note fragments, confidentiality boundary reminders, and explicit risk-change follow-up.",
      input:
        "Write a BIRP counseling record from today's de-identified session note. The client described crying after a roommate conflict, sleep worse for three nights, and said 'sometimes I just want to disappear for a bit,' but denied a current suicide plan or intent. 咨询师回顾了保密边界，示范了 grounding steps，并确认如果今晚情绪明显升级，她会联系一位朋友。Keep the BIRP structure clear, document the risk change cautiously, and preserve counselor-facing follow-up actions only.",
      output_style: "institutional_record",
    },
    {
      id: "conceptualization-criticism-cycle",
      title: "W4 Demo: CBT conceptualization",
      workflow: "W4",
      summary: "A de-identified framework-specific conceptualization request for supervision-style review.",
      input:
        "Build a CBT case conceptualization for this de-identified case. The client is a 26-year-old teacher who becomes intensely anxious before performance reviews, replays criticism for days, and then avoids replying to colleagues. She grew up with frequent comparisons to higher-performing cousins. After a recent conflict with her supervisor, she reported poor sleep and thoughts such as 'If I make one mistake, everyone will see I am inadequate.' She denied suicide plans. Separate known facts, working hypotheses, risk considerations, and questions that still need verification.",
      output_style: "supervision_summary",
    },
    {
      id: "conceptualization-bilingual-session-note-boundary",
      title: "W4 Demo: Bilingual session-note to conceptualization",
      workflow: "W4",
      summary: "A bilingual boundary case where today's session note is only source material for a CBT conceptualization rather than a counseling record.",
      input:
        "请根据今天session note整理CBT概念化，保留working hypotheses，不要写成咨询记录。Separate known facts, working hypotheses, risk considerations, and questions that still need verification.",
      output_style: "supervision_summary",
    },
    {
      id: "next-session-criticism-cycle",
      title: "W5 Demo: Next-session plan",
      workflow: "W5",
      summary: "A bounded single-session planning request that stays framework-aware without turning into a roadmap.",
      input:
        "Create a CBT next-session plan for this de-identified case. The client is a 26-year-old teacher who becomes intensely anxious before performance reviews, replays criticism for days, and avoids replying to colleagues after conflicts. Last session clarified a criticism-anxiety-avoidance cycle, and she denied suicide plans. Generate one bounded plan for the next counseling session only, including the session goal, focus areas, suggested questions, risk check points, and any optional between-session task that would still need counselor judgment.",
      output_style: "supervision_summary",
    },
    {
      id: "roadmap-criticism-cycle",
      title: "W6 Demo: Counseling roadmap",
      workflow: "W6",
      summary: "A bounded multi-session roadmap request that stays framework-aware without turning into a rigid treatment prescription.",
      input:
        "Create an integrative counseling roadmap for this de-identified case. The client is a 26-year-old teacher who becomes intensely anxious before performance reviews, replays criticism for days, and avoids replying to colleagues after conflicts. Earlier work identified a likely criticism-anxiety-avoidance cycle, poor sleep after supervisor conflicts, and no reported suicide plan. Build a bounded roadmap with phases, hypotheses to verify, session focus options, risk monitoring checkpoints, collaboration or referral reminders, and explicit do-not-do boundaries.",
      output_style: "supervision_summary",
    },
    {
      id: "roadmap-bilingual-session-note-source-material",
      title: "W6 Demo: Bilingual session-note to roadmap",
      workflow: "W6",
      summary: "A bilingual boundary case where today's session note is only source material for a phased multi-session roadmap rather than a counseling record.",
      input:
        "请把今天的session note作为素材，整理接下来几次咨询的路线图，包含 immediate next session 和 later phases，保留风险检查点，不要写成咨询记录。",
      output_style: "supervision_summary",
    },
  ],
  templates: [],
  privacy_notice: "Use de-identified demo material only. Avoid names, phone numbers, IDs, and real client data in public MVP validation.",
};

const $ = (id) => document.getElementById(id);
const INTRO_KEY = "counselor_agent_intro_seen";
const SIDE_COLLAPSED_KEY = "counselor_agent_side_collapsed";
const SIDE_WIDTH_KEY = "counselor_agent_side_width";
const LOGIN_USERNAME_KEY = "counselor_agent_login_username";
const LOCALE_KEY = "counselor_agent_locale";
const DEFAULT_LOCALE = "zh-CN";
const SUPPORTED_LOCALES = ["zh-CN", "en"];
const MESSAGES = {
  "zh-CN": {
    "common.none": "无",
    "intro.badge": "Counselor Assistant",
    "intro.title": "一次粘贴咨询材料，剩下交给工作台自动分流。",
    "intro.body": "这个产品可以准备首访信息收集提纲、整理已完成的初访记录、组织生物心理社会背景、生成咨询记录、输出理论取向个案概念化，并在可见的隐私与审阅边界下完成 Word 模板填充。",
    "intro.roll.w1": "首访准备",
    "intro.roll.w2": "个案背景整理（BPS）",
    "intro.roll.w3": "咨询记录生成",
    "intro.roll.w4": "CBT 个案概念化",
    "intro.roll.w5": "下次会谈计划",
    "intro.roll.w6": "多次会谈路线图",
    "intro.roll.risk": "风险边界提醒",
    "intro.roll.upload": "Word 模板上传",
    "intro.roll.scan": "模板槽位扫描",
    "intro.roll.history": "运行历史与导出",
    "intro.roll.gov": "工作台治理",
    "intro.open": "进入工作台",
    "intro.skip": "跳过介绍",
    "login.kicker": "中文优先",
    "login.title": "咨询师工作台登录",
    "login.body": "先用去标识化材料做验证。默认测试账号可直接进入，后续再替换为正式工作台账户。",
    "login.demo.label": "测试账号",
    "login.demo.value": "demo / demo123",
    "login.username": "用户名",
    "login.usernamePlaceholder": "输入用户名",
    "login.password": "密码",
    "login.passwordPlaceholder": "输入密码",
    "login.confirmPassword": "确认密码",
    "login.confirmPasswordPlaceholder": "再次输入密码",
    "login.inviteCode": "邀请码",
    "login.inviteCodePlaceholder": "输入邀请码",
    "login.submit": "登录",
    "login.replay": "重新看介绍",
    "topbar.brand": "Counselor Assistant",
    "topbar.caption": "将咨询任务路由成结构化草稿、记录、导出和模板结果。",
    "topbar.logout": "退出登录",
    "workflow.AUTO": "自动识别",
    "workflow.W1": "首访准备 / 首访总结",
    "workflow.W2": "个案背景（BPS）",
    "workflow.W3": "咨询记录",
    "workflow.W4": "个案概念化",
    "workflow.W5": "下次会谈计划",
    "workflow.W6": "咨询路线图",
    "workflow.TEMPLATE": "模板起草",
    "auth.mode.login": "登录",
    "auth.mode.signup": "创建工作台",
    "auth.hint.loginOnly": "请使用当前分配的工作台账号登录。",
    "auth.hint.loginOrSignup": "可以直接登录，也可以为试用创建独立工作台账号。",
    "auth.hint.signupInvite": "使用部署邀请码创建一个隔离的咨询师工作台。",
    "auth.hint.signupOpen": "在当前部署上创建一个隔离的咨询师工作台。",
    "auth.pending.login": "正在登录...",
    "auth.pending.signup": "正在创建工作台...",
    "auth.signedInAs": "已登录：{username}",
    "auth.signedOut": "已退出登录。",
    "demo.library": "演示资料库",
    "demo.signIn": "登录后可加载一键演示案例和内置模板。",
    "demo.scenariosPlaceholder": "这里会显示去标识化的示例工作流。",
    "demo.templatesPlaceholder": "这里会显示内置 Word 模板。",
    "demo.loadedWorkflow": "已加载 {workflow} 示例",
    "demo.loadedScenario": "已加载演示场景：{title}。",
    "demo.sampleLoaded": "{title}\n\n{summary}\n\n示例输入已填入编辑区。检查后点击“运行”即可发起真实模型调用。",
    "demo.templateLoaded": "已选择内置模板：{title}。现在可以扫描槽位或开始起草。",
    "demo.loadSample": "加载示例",
    "demo.useTemplate": "使用模板",
    "demo.noneScenario": "当前环境没有可用的演示场景。",
    "demo.noneTemplate": "当前环境没有找到内置 Word 模板。",
    "demo.privacy": "只使用去标识化演示材料。不要输入真实姓名、电话、证件号或完整个案信息。",
    "account.title": "工作台账号",
    "account.signedOut": "登录后可查看当前工作台账号，并在需要时轮换密码。",
    "account.signedIn": "当前账号：{username}。在交接咨询师或凭证变更后，请及时轮换工作台密码。",
    "governance.title": "数据控制",
    "governance.signedOut": "先检查存储、上传上限和保留策略，再用托管环境做试点验证。",
    "deployment.title": "部署就绪度",
    "deployment.signedOut": "登录后可查看模型访问、工作台认证、保留策略和存储持久性。",
    "artifact.downloadWord": "下载可编辑 Word 文档",
    "workspace.export": "备份工作台",
    "workspace.restore": "恢复备份",
    "workspace.refresh": "刷新数据状态",
    "workspace.prune": "清理过期数据",
    "workspace.clear": "清空工作台",
    "workspace.backupLabel": "工作台备份（.zip）",
    "password.loginFirst": "请先登录，再修改工作台密码。",
    "password.fillFields": "请先填写当前密码、新密码和确认密码。",
    "password.updated": "密码已更新。",
    "status.waiting": "等待输入",
  },
  en: {
    "common.none": "None",
    "intro.badge": "Counselor Assistant",
    "intro.title": "Paste counselor material once. Let the workspace route the rest.",
    "intro.body": "The product can prepare initial-interview guides, summarize completed intake notes, organize biopsychosocial case backgrounds, draft session records, build framework-based conceptualizations, and fill Word templates while keeping privacy and review boundaries visible.",
    "intro.roll.w1": "Initial interview",
    "intro.roll.w2": "Case background (BPS)",
    "intro.roll.w3": "Session note drafting",
    "intro.roll.w4": "CBT conceptualization",
    "intro.roll.w5": "Next-session planning",
    "intro.roll.w6": "Counseling roadmap",
    "intro.roll.risk": "Risk boundary reminders",
    "intro.roll.upload": "Word template upload",
    "intro.roll.scan": "Template slot scan",
    "intro.roll.history": "Run history and exports",
    "intro.roll.gov": "Workspace governance",
    "intro.open": "Open workspace",
    "intro.skip": "Skip intro",
    "login.kicker": "Chinese first",
    "login.title": "Counselor workspace sign-in",
    "login.body": "Use de-identified materials for validation first. The default demo credentials can enter now, and you can replace them with formal workspace credentials later.",
    "login.demo.label": "Demo credentials",
    "login.demo.value": "demo / demo123",
    "login.username": "Username",
    "login.usernamePlaceholder": "Enter username",
    "login.password": "Password",
    "login.passwordPlaceholder": "Enter password",
    "login.confirmPassword": "Confirm password",
    "login.confirmPasswordPlaceholder": "Confirm password",
    "login.inviteCode": "Invite code",
    "login.inviteCodePlaceholder": "Enter invite code",
    "login.submit": "Sign in",
    "login.replay": "Replay intro",
    "topbar.brand": "Counselor Assistant",
    "topbar.caption": "Route counselor tasks into structured drafts, notes, exports, and template outputs.",
    "topbar.logout": "Sign out",
    "workflow.AUTO": "Auto detect",
    "workflow.W1": "Initial interview",
    "workflow.W2": "Case background (BPS)",
    "workflow.W3": "Session note",
    "workflow.W4": "Conceptualization",
    "workflow.W5": "Next-session plan",
    "workflow.W6": "Counseling roadmap",
    "workflow.TEMPLATE": "Template draft",
    "auth.mode.login": "Sign in",
    "auth.mode.signup": "Create workspace",
    "auth.hint.loginOnly": "Sign in with your assigned workspace credentials.",
    "auth.hint.loginOrSignup": "Sign in, or create a separate counselor workspace for pilot use.",
    "auth.hint.signupInvite": "Create an isolated counselor workspace with the deployment invite code.",
    "auth.hint.signupOpen": "Create an isolated counselor workspace on this deployment.",
    "auth.pending.login": "Signing in...",
    "auth.pending.signup": "Creating workspace...",
    "auth.signedInAs": "Signed in as {username}",
    "auth.signedOut": "Signed out.",
    "demo.library": "Demo library",
    "demo.signIn": "Sign in to load one-click demos and built-in templates.",
    "demo.scenariosPlaceholder": "De-identified sample workflows will appear here.",
    "demo.templatesPlaceholder": "Bundled Word templates will appear here.",
    "demo.loadedWorkflow": "Loaded {workflow} demo",
    "demo.loadedScenario": "Loaded demo scenario: {title}.",
    "demo.sampleLoaded": "{title}\n\n{summary}\n\nThe sample input has been loaded into the composer. Review it and click Run to start a real model call.",
    "demo.templateLoaded": "Built-in template set to {title}. You can scan slots or start drafting now.",
    "demo.loadSample": "Load sample",
    "demo.useTemplate": "Use template",
    "demo.noneScenario": "No demo scenarios are available in this environment.",
    "demo.noneTemplate": "No bundled Word templates were found.",
    "demo.privacy": "Use de-identified demo material only. Avoid names, phone numbers, IDs, and real client data in public MVP validation.",
    "account.title": "Workspace access",
    "account.signedOut": "Sign in to review the active workspace account and rotate its password when needed.",
    "account.signedIn": "Signed in as {username}. Rotate this workspace password after counselor handoff or any credential change.",
    "governance.title": "Data controls",
    "governance.signedOut": "Review storage, upload limits, and retention before using hosted pilot data.",
    "deployment.title": "Deployment readiness",
    "deployment.signedOut": "Sign in to review model access, workspace auth, retention, and storage durability before pilot launch.",
    "artifact.downloadWord": "Download editable Word document",
    "workspace.export": "Backup workspace",
    "workspace.restore": "Restore backup",
    "workspace.refresh": "Refresh data status",
    "workspace.prune": "Prune expired data",
    "workspace.clear": "Clear workspace",
    "workspace.backupLabel": "Workspace backup (.zip)",
    "password.loginFirst": "Sign in before changing the workspace password.",
    "password.fillFields": "Enter the current password and confirm the new password first.",
    "password.updated": "Password updated.",
    "status.waiting": "Waiting for input",
  },
};

function formatMessage(template, params = {}) {
  return String(template || "").replace(/\{(\w+)\}/g, (_match, key) => String(params[key] ?? ""));
}

function t(key, params = {}) {
  const locale = SUPPORTED_LOCALES.includes(state.locale) ? state.locale : DEFAULT_LOCALE;
  const catalog = MESSAGES[locale] || MESSAGES[DEFAULT_LOCALE];
  const fallback = MESSAGES.en || {};
  return formatMessage(catalog[key] || fallback[key] || key, params);
}

function setLocaleControlVisibility(workspaceVisible) {
  setElementHidden("globalLocaleSwitch", workspaceVisible);
  setElementHidden("workspaceLocaleSwitch", !workspaceVisible);
}

function applyLocale(locale = DEFAULT_LOCALE) {
  state.locale = SUPPORTED_LOCALES.includes(locale) ? locale : DEFAULT_LOCALE;
  localStorage.setItem(LOCALE_KEY, state.locale);
  document.documentElement.lang = state.locale;
  document.querySelectorAll("[data-i18n]").forEach((node) => {
    node.textContent = t(node.dataset.i18n);
  });
  document.querySelectorAll("[data-i18n-placeholder]").forEach((node) => {
    node.placeholder = t(node.dataset.i18nPlaceholder);
  });
  ["localeZhButton", "workspaceLocaleZhButton"].forEach((id) => {
    const button = $(id);
    if (button) button.classList.toggle("active", state.locale === "zh-CN");
  });
  ["localeEnButton", "workspaceLocaleEnButton"].forEach((id) => {
    const button = $(id);
    if (button) button.classList.toggle("active", state.locale === "en");
  });
  updateAuthModeUi();
  initializeWorkspaceBackupUi();
  renderAccountSummary(state.user);
  renderWorkspaceGovernance(null);
  renderDeploymentReadiness(state.deploymentReadiness);
  renderWordDownloadAction(state.pendingRun ? null : state.lastRunData);
  if (state.demoCatalog) {
    renderDemoCatalog(state.demoCatalog);
  } else {
    clearDemoCatalog();
  }
  const runStatus = $("runStatus");
  if (runStatus && runStatus.classList.contains("idle")) {
    runStatus.textContent = t("status.waiting");
  }
}

function clearNode(node) {
  if (!node) {
    return;
  }
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function setElementHidden(id, hidden) {
  const node = $(id);
  if (node) {
    node.hidden = Boolean(hidden);
  }
}

function messageText(data) {
  if (data === null || data === undefined) {
    return "";
  }
  return String(data);
}

function renderConversation() {
  const list = $("messageList");
  if (!list) {
    return;
  }
  clearNode(list);
  const messages = state.conversation.length
    ? state.conversation
    : [{ role: "assistant", text: "你好。把首访材料、会谈笔记或你想完成的咨询任务写在下面，我会先自动识别工作流，再把结果放在这里供你复核。" }];
  messages.forEach((message) => {
    const article = document.createElement("article");
    article.className = `message message-${message.role}${message.pending ? " message-pending" : ""}`;
    if (article.dataset) {
      article.dataset.message = messageText(message.text);
    }
    const avatar = document.createElement("div");
    avatar.className = "message-avatar";
    avatar.setAttribute("aria-hidden", "true");
    avatar.textContent = message.role === "user" ? "你" : "CA";
    const body = document.createElement("div");
    body.className = "message-body";
    const role = document.createElement("span");
    role.className = "message-role";
    role.textContent = message.role === "user" ? "你的材料" : "工作台";
    const paragraph = document.createElement("p");
    paragraph.textContent = messageText(message.text);
    if (message.pending) {
      paragraph.className = "typing-dots";
    }
    body.append(role, paragraph);
    article.append(avatar, body);
    list.appendChild(article);
  });
  list.scrollTop = list.scrollHeight;
}

function appendConversationMessage(role, text, options = {}) {
  const normalized = messageText(text).trim();
  if (!normalized && !options.pending) {
    return;
  }
  const last = state.conversation[state.conversation.length - 1];
  if (!options.pending && last && last.role === role && last.text === normalized) {
    return;
  }
  state.conversation.push({ role, text: normalized, pending: Boolean(options.pending) });
  renderConversation();
}

function removePendingConversationMessage() {
  state.conversation = state.conversation.filter((message) => !message.pending);
}

function setCaseContext(caseRecord = null) {
  const context = $("caseContext");
  if (!context) {
    return;
  }
  context.textContent = caseRecord
    ? `${caseRecord.title || "当前个案"}${caseRecord.client_code ? ` · ${caseRecord.client_code}` : ""}`
    : "未选择个案";
}

const SAFE_ERROR_MESSAGES = Object.freeze({
  authentication_required: "登录状态已失效，请重新登录。",
  invalid_credentials: "用户名或密码不正确。",
  invite_invalid: "邀请码无效，请检查后重试。",
  input_required: "请先填写去标识化材料。",
  title_required: "请先填写个案标题。",
  case_not_found: "未找到该个案，请刷新后重试。",
  run_not_found: "未找到该运行记录，请刷新后重试。",
  artifact_not_found: "未找到该文件，请刷新后重试。",
  document_not_found: "未找到当前文档，请刷新后重试。",
  document_revision_conflict: "文档已被更新，请加载最新内容后重试。",
  revision_conflict: "文档已被更新，请加载最新内容后重试。",
  backup_invalid: "工作台备份无效，请选择有效的 .zip 文件。",
  confirmation_required: "确认信息不匹配，操作未执行。",
  receipt_invalid: "图片预览已失效，请重新导入并识别。",
  ocr_busy: "当前识别尚未结束，请稍候。",
  ocr_capacity: "识别服务繁忙，请稍后重试。",
  material_not_found: "这份图片材料不存在或无法访问。",
});

function safeErrorMessage(error, fallback = "操作没有完成，请稍后重试。") {
  const source = error && typeof error === "object" ? error : {};
  const code = String(source.code || (source.data && source.data.code) || "").trim().toLowerCase();
  if (code && SAFE_ERROR_MESSAGES[code]) {
    return SAFE_ERROR_MESSAGES[code];
  }
  const status = Number(source.status || (source.data && source.data.status));
  if (status === 401) {
    return SAFE_ERROR_MESSAGES.authentication_required;
  }
  if (status === 403) {
    return "当前账号没有权限执行此操作。";
  }
  if (status === 404) {
    return "请求的资源不存在或已失效。";
  }
  if (status === 409) {
    return SAFE_ERROR_MESSAGES.revision_conflict;
  }
  if (status === 413) {
    return "文件超过当前大小限制。";
  }
  if (status === 429) {
    return "请求过于频繁，请稍后重试。";
  }
  if (status >= 500) {
    return "服务暂时不可用，请稍后重试。";
  }
  return fallback;
}

function userFacingError(error, fallback = "这次生成没有完成。请检查材料后重试，已输入的内容仍保留在输入区。") {
  return safeErrorMessage(error, fallback);
}

function setRetryVisibility(visible) {
  const retry = $("retryRunButton");
  if (retry) {
    retry.hidden = !visible;
  }
}

function setStatus(text, kind = "idle") {
  const status = $("runStatus");
  if (!status) {
    return;
  }
  status.textContent = text;
  status.className = `status ${kind}`;
}

function setWorkspaceNotice(message = "", kind = "idle") {
  const notice = $("workspaceNotice");
  if (!notice) {
    return;
  }
  notice.textContent = message || "";
  notice.dataset.state = kind;
}

function setTemplateStatus(message = "", title = "模板状态") {
  const box = $("templateSummary");
  if (!box) {
    return;
  }
  box.innerHTML = "";
  const heading = document.createElement("strong");
  heading.textContent = title;
  const body = document.createElement("span");
  body.textContent = message;
  box.append(heading, body);
}

function setSelectedTemplate(ref, label, message = "") {
  state.selectedTemplateRef = ref || "";
  state.selectedTemplateLabel = label || "";
  if (label) {
    $("templatePath").value = label;
  }
  if (message) {
    setTemplateStatus(message);
  }
}

function clearSelectedTemplate() {
  state.selectedTemplateRef = "";
  state.selectedTemplateLabel = "";
}

function syncTemplateSelectionFromInput() {
  if (!state.selectedTemplateRef) {
    return;
  }
  if ($("templatePath").value.trim() !== state.selectedTemplateLabel) {
    clearSelectedTemplate();
  }
}

async function postJson(url, payload, options = {}) {
  const requestAccountGeneration = state.accountGeneration;
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal: options.signal,
  });

  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = { message: "Response was not valid JSON." };
  }

  if (!response.ok) {
    if (response.status === 401 && requestAccountGeneration === state.accountGeneration) {
      showLogin();
    }
    throw createHttpError(response, data);
  }
  return data;
}

function createHttpError(response, data = {}) {
  const error = new Error(data.message || "Request failed.");
  error.status = response.status;
  error.code = data.code || "";
  error.data = data;
  if (data.document) {
    error.current = data.document;
  }
  return error;
}

async function getJson(url, options = {}) {
  const requestAccountGeneration = state.accountGeneration;
  const response = await fetch(url, { signal: options.signal });
  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = { message: "Response was not valid JSON." };
  }
  if (!response.ok) {
    if (response.status === 401 && requestAccountGeneration === state.accountGeneration) {
      showLogin();
    }
    throw createHttpError(response, data);
  }
  return data;
}

function continuationRequestId(localRequestId) {
  state.continuationRequestSerial += 1;
  return `wb-${Date.now().toString(36)}-${state.continuationRequestSerial}-${String(localRequestId || 0)}`;
}

async function requestContinuation(value, { signal, requestId } = {}) {
  const prefix = String(value || "").slice(-4000);
  const apiRequestId = continuationRequestId(requestId);
  const payload = {
    request_id: apiRequestId,
    prefix,
    context: "",
    enabled: true,
  };
  const caseId = Number(selectedCaseId());
  if (Number.isInteger(caseId) && caseId > 0) {
    payload.case_id = caseId;
  }
  const response = await fetch("/api/continue", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
    signal,
  });
  let data = null;
  try {
    data = await response.json();
  } catch (_error) {
    data = { message: "Continuation failed." };
  }
  if (!response.ok) {
    throw createHttpError(response, data);
  }
  if (data.request_id !== apiRequestId) {
    const stale = new Error("Stale continuation response.");
    stale.name = "AbortError";
    throw stale;
  }
  return { text: typeof data.completion === "string" ? data.completion : "" };
}

function applyAuthConfig(config = {}) {
  state.authConfig = {
    signup_enabled: Boolean(config.signup_enabled),
    invite_required: Boolean(config.invite_required),
  };
  $("authModeSignup").hidden = !state.authConfig.signup_enabled;
  if (!state.authConfig.signup_enabled && state.authMode === "signup") {
    state.authMode = "login";
  }
  updateAuthModeUi();
}

function updateAuthModeUi() {
  const signupMode = state.authMode === "signup";
  $("signupConfirmWrap").hidden = !signupMode;
  $("signupInviteWrap").hidden = !signupMode || !state.authConfig.invite_required;
  $("authModeLogin").textContent = t("auth.mode.login");
  $("authModeSignup").textContent = t("auth.mode.signup");
  $("loginSubmitButton").textContent = signupMode ? t("auth.mode.signup") : t("auth.mode.login");
  $("authModeLogin").disabled = !signupMode;
  $("authModeSignup").disabled = signupMode;
  $("authModeHint").textContent = signupMode
    ? state.authConfig.invite_required
      ? t("auth.hint.signupInvite")
      : t("auth.hint.signupOpen")
    : state.authConfig.signup_enabled
      ? t("auth.hint.loginOrSignup")
      : t("auth.hint.loginOnly");
}

function setAuthMode(mode) {
  state.authMode = mode === "signup" ? "signup" : "login";
  updateAuthModeUi();
  $("loginMessage").textContent = "";
}

function showLogin(message = "") {
  $("loginOverlay").classList.remove("hidden");
  setLocaleControlVisibility(false);
  $("loginMessage").textContent = message;
  updateAuthModeUi();
}

function hideLogin() {
  $("loginOverlay").classList.add("hidden");
  setLocaleControlVisibility(true);
  $("loginMessage").textContent = "";
}

function showIntro() {
  $("introOverlay").classList.remove("hidden");
  $("loginOverlay").classList.add("hidden");
  setLocaleControlVisibility(false);
}

function hideIntro() {
  $("introOverlay").classList.add("hidden");
}

function completeIntro() {
  localStorage.setItem(INTRO_KEY, "1");
  hideIntro();
  if (state.user) {
    hideLogin();
  } else {
    showLogin();
  }
}

function shouldShowIntro() {
  if (new URLSearchParams(window.location.search).get("intro") === "1") {
    return true;
  }
  return localStorage.getItem(INTRO_KEY) !== "1";
}

function workspace() {
  return typeof document.querySelector === "function" ? document.querySelector(".workspace") : null;
}

function setSideCollapsed(collapsed) {
  const shell = workspace();
  if (shell) {
    shell.classList.toggle("side-collapsed", collapsed);
  }
  localStorage.setItem(SIDE_COLLAPSED_KEY, collapsed ? "1" : "0");
}

function applySavedSidePanelState() {
  const savedWidth = Number(localStorage.getItem(SIDE_WIDTH_KEY));
  if (savedWidth >= 220 && savedWidth <= 420) {
    document.documentElement.style.setProperty("--side-width", `${savedWidth}px`);
  }
  setSideCollapsed(localStorage.getItem(SIDE_COLLAPSED_KEY) === "1");
}

function beginSideResize(event) {
  const shell = workspace();
  if (!shell || shell.classList.contains("side-collapsed")) {
    return;
  }
  event.preventDefault();
  const startX = event.clientX;
  const currentWidth = document.querySelector(".side-panel").getBoundingClientRect().width;
  shell.classList.add("resizing");

  function move(pointerEvent) {
    const nextWidth = Math.min(420, Math.max(220, currentWidth + pointerEvent.clientX - startX));
    document.documentElement.style.setProperty("--side-width", `${nextWidth}px`);
    localStorage.setItem(SIDE_WIDTH_KEY, String(Math.round(nextWidth)));
  }

  function stop() {
    shell.classList.remove("resizing");
    window.removeEventListener("pointermove", move);
    window.removeEventListener("pointerup", stop);
  }

  window.addEventListener("pointermove", move);
  window.addEventListener("pointerup", stop);
}

function selectedCaseId() {
  return $("caseSelect").value || "";
}

function selectedCaseRecord() {
  const caseRecord = state.caseDetail && state.caseDetail.case;
  if (!caseRecord || String(caseRecord.id) !== String(selectedCaseId())) {
    return null;
  }
  return caseRecord;
}

function selectedCaseTitle() {
  const caseRecord = selectedCaseRecord();
  return caseRecord ? caseRecord.title : "";
}

function selectedClientCode() {
  const caseRecord = selectedCaseRecord();
  return caseRecord ? caseRecord.client_code || "" : "";
}

function canFillFromStructured() {
  return Boolean(state.runId && state.structuredOutput);
}

function updateTemplateAvailability() {
  $("fillTemplateButton").disabled = !canFillFromStructured();
}

function formatTimestamp(value) {
  if (!value) {
    return "Unknown time";
  }
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString("zh-CN", { hour12: false });
}

function formatBytes(value) {
  const bytes = Number(value || 0);
  if (!Number.isFinite(bytes) || bytes <= 0) {
    return "0 B";
  }
  if (bytes < 1024) {
    return `${bytes} B`;
  }
  if (bytes < 1024 * 1024) {
    return `${(bytes / 1024).toFixed(1)} KB`;
  }
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function addStackPlaceholder(id, text) {
  const container = $(id);
  clearNode(container);
  const item = document.createElement("div");
  item.className = "stack-item";
  const label = document.createElement("span");
  label.textContent = text;
  item.appendChild(label);
  container.appendChild(item);
}

function createDownloadLink(url, label) {
  if (!url) {
    return null;
  }
  const link = document.createElement("a");
  link.className = "download-link";
  link.href = url;
  link.textContent = label;
  link.download = "";
  return link;
}

function createActionButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "link-button";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

function createMiniGhostButton(label, onClick) {
  const button = document.createElement("button");
  button.type = "button";
  button.className = "ghost-button mini-button";
  button.textContent = label;
  button.addEventListener("click", onClick);
  return button;
}

function workflowLabel(workflow) {
  return t(`workflow.${workflow || "AUTO"}`);
}

function ensureDeleteCaseButton() {
  let button = $("deleteCaseButton");
  if (button) {
    return button;
  }
  const exportButton = $("exportCaseButton");
  if (!exportButton) {
    return null;
  }
  button = document.createElement("button");
  button.id = "deleteCaseButton";
  button.type = "button";
  button.className = "ghost-button wide danger-button";
  button.textContent = "Delete case";
  exportButton.insertAdjacentElement("afterend", button);
  return button;
}

function updateCaseActions() {
  const hasCase = Boolean(selectedCaseId());
  $("saveCaseButton").disabled = !selectedCaseRecord();
  $("exportCaseButton").disabled = !hasCase;
  const deleteButton = ensureDeleteCaseButton();
  if (deleteButton) {
    deleteButton.disabled = !hasCase;
  }
}

function clearDemoCatalog(message = "") {
  state.demoCatalog = null;
  $("demoCatalogStatus").innerHTML = `<strong>${t("demo.library")}</strong><span>${message || t("demo.signIn")}</span>`;
  addStackPlaceholder("demoStarterList", t("demo.scenariosPlaceholder"));
  addStackPlaceholder("demoTemplateList", t("demo.templatesPlaceholder"));
}

function applyDemoTemplate(templateRef, title = "template") {
  setSelectedTemplate(
    templateRef,
    title,
    t("demo.templateLoaded", { title }),
  );
  setWorkspaceNotice(t("demo.templateLoaded", { title }), "success");
}

function applyDemoScenario(scenarioId) {
  const scenario = (state.demoCatalog && state.demoCatalog.scenarios || []).find((item) => item.id === scenarioId);
  if (!scenario) {
    return;
  }
  $("inputText").value = scenario.input || "";
  $("outputStyleSelect").value = scenario.output_style || "default";
  $("outputCustomStyle").value = "";
  setStatus(t("demo.loadedWorkflow", { workflow: workflowLabel(scenario.workflow) }), "idle");
  setWorkspaceNotice(t("demo.loadedScenario", { title: scenario.title }), "success");
}

function renderDemoCatalog(payload) {
  state.demoCatalog = payload;
  $("demoCatalogStatus").innerHTML = `<strong>${t("demo.library")}</strong><span>${payload.privacy_notice || t("demo.privacy")}</span>`;

  const starterList = $("demoStarterList");
  clearNode(starterList);
  (payload.scenarios || []).forEach((scenario) => {
    const card = document.createElement("div");
    card.className = "demo-card";
    const title = document.createElement("strong");
    title.textContent = scenario.title;
    const summary = document.createElement("span");
    summary.textContent = `${workflowLabel(scenario.workflow)} | ${scenario.summary}`;
    const actions = document.createElement("div");
    actions.className = "button-row";
    actions.appendChild(createMiniGhostButton(t("demo.loadSample"), () => applyDemoScenario(scenario.id)));
    card.append(title, summary, actions);
    starterList.appendChild(card);
  });
  if (!starterList.children.length) {
    addStackPlaceholder("demoStarterList", t("demo.noneScenario"));
  }

  const templateList = $("demoTemplateList");
  clearNode(templateList);
  (payload.templates || []).forEach((template) => {
    const card = document.createElement("div");
    card.className = "demo-card";
    const title = document.createElement("strong");
    title.textContent = template.title;
    const summary = document.createElement("span");
    summary.textContent = template.summary || template.title;
    const actions = document.createElement("div");
    actions.className = "button-row";
    actions.appendChild(createMiniGhostButton(t("demo.useTemplate"), () => applyDemoTemplate(template.template_ref, template.title)));
    card.append(title, summary, actions);
    templateList.appendChild(card);
  });
  if (!templateList.children.length) {
    addStackPlaceholder("demoTemplateList", t("demo.noneTemplate"));
  }
}

async function loadDemoCatalog() {
  invalidateDemoLoad();
  const sequence = state.demoLoadSequence;
  const accountContext = captureAccountContext();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.demoLoadController = controller;
  const isCurrent = () => (
    sequence === state.demoLoadSequence
    && isAccountContextCurrent(accountContext)
  );
  try {
    const payload = await postJson(
      "/api/cases",
      { action: "demo_catalog" },
      { signal: controller && controller.signal },
    );
    if (!isCurrent()) {
      return;
    }
    if (Array.isArray(payload.scenarios) && payload.scenarios.length) {
      renderDemoCatalog(payload);
      return;
    }
    renderDemoCatalog({ ...FALLBACK_DEMO_CATALOG, templates: payload.templates || [] });
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) {
      return;
    }
    renderDemoCatalog(FALLBACK_DEMO_CATALOG);
  } finally {
    if (sequence === state.demoLoadSequence) {
      state.demoLoadController = null;
    }
  }
}

function actionLabel(action) {
  return {
    "workflow.run": "工作流运行",
    "template.draft": "模板草稿",
    "file.upload": "文件上传",
    "case.create": "已创建个案",
    "case.update": "已更新个案",
    "case.export": "个案导出",
    "workspace.export": "工作区备份",
    "workspace.restore": "工作区恢复",
  }[action] || action;
}

function formatTemplateSummary(data) {
  const summary = data.summary || {};
  return `已识别 ${summary.total_slots || 0} 个字段，其中 ${summary.fillable_slots || 0} 个可填，${summary.prefilled_slots || 0} 个已有内容。`;
}

function formatReportSummary(report) {
  if (!report || typeof report !== "object") {
    return "模板处理已完成，可下载结果并继续复核。";
  }
  const filled = report.filled_fields || [];
  const drafted = report.drafted_fields || [];
  const kept = report.kept_fields || [];
  const skipped = report.skipped_fields || [];
  const unfilled = report.unfilled_fields || [];
  const issues = report.issues || [];
  const reviewCount = skipped.length + unfilled.length + issues.length;
  return `已填 ${filled.length} 个字段，起草 ${drafted.length} 个，保留 ${kept.length} 个。` +
    (reviewCount ? ` 还有 ${reviewCount} 项需要复核。` : " 所有已识别字段均已处理。");
}

function renderCaseExportSummary(data) {
  const box = $("caseExportSummary");
  box.innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = "个案导出";
  const body = document.createElement("span");
  if (!data || !data.download_url) {
    body.textContent = "选择个案后，可打包笔记、上传文件、历史运行和生成结果。";
    box.append(title, body);
    return;
  }
  const manifest = data.manifest || {};
  const artifacts = manifest.artifacts || {};
  body.textContent = `包含 ${artifacts.run_count || 0} 次运行、${artifacts.upload_count || 0} 个上传文件和 ${artifacts.audit_log_count || 0} 条活动记录。`;
  box.append(title, body, createDownloadLink(data.download_url, "下载个案资料"));
}

function renderWorkspaceBackupSummary(data) {
  const box = $("workspaceBackupSummary");
  if (!box) {
    return;
  }
  box.innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = "工作台备份";
  const body = document.createElement("span");
  if (!data || !data.download_url) {
    body.textContent = "可下载当前账号的个案、上传文件、历史运行和活动记录，用于恢复到新的实例。";
    box.append(title, body);
    return;
  }
  const counts = (data.manifest && data.manifest.counts) || {};
  body.textContent = `包含 ${counts.cases || 0} 个个案、${counts.uploads || 0} 个上传文件和 ${counts.runs || 0} 次运行。`;
  box.append(title, body, createDownloadLink(data.download_url, "下载工作台备份"));
}

function renderAccountSummary(user = state.user) {
  const box = $("accountSummary");
  if (!box) {
    return;
  }
  box.innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = t("account.title");
  const body = document.createElement("span");
  if (!user) {
    body.textContent = t("account.signedOut");
    box.append(title, body);
    return;
  }
  body.textContent = t("account.signedIn", { username: user.username });
  box.append(title, body);
}

function renderWorkspaceGovernance(data) {
  const box = $("workspaceGovernanceSummary");
  if (!box) {
    return;
  }
  const activeData = data || state.workspaceGovernance;
  const policy = (activeData && activeData.policy) || state.workspacePolicy || {};
  if (data && data.policy) {
    state.workspacePolicy = data.policy;
  }
  if (data) {
    state.workspaceGovernance = data;
  }
  const summary = (activeData && activeData.summary) || null;
  box.innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = t("governance.title");
  const body = document.createElement("span");
  if (!summary) {
    body.textContent = t("governance.signedOut");
    box.append(title, body);
    return;
  }
  const counts = summary.counts || {};
  const storage = summary.storage || {};
  const retentionLabel = policy.retention_days ? `${policy.retention_days} days` : "Manual only";
  body.textContent =
    `${counts.cases || 0} cases, ${counts.uploads || 0} uploads, ${counts.run_artifacts || 0} saved runs, ` +
    `${formatBytes(storage.total_bytes || 0)} total. Upload cap ${formatBytes(policy.max_upload_bytes || 0)}, retention ${retentionLabel}.`;
  box.append(title, body);
}

function updateLoginCredentialHint(readiness = null) {
  const hint = $("loginCredentialHint");
  if (!hint) {
    return;
  }
  if (readiness && Array.isArray(readiness.checks)) {
    const operatorCheck = readiness.checks.find((item) => item && item.id === "operator_auth");
    state.demoCredentialsVisible = operatorCheck ? operatorCheck.status !== "pass" : true;
  }
  if (state.demoCredentialsVisible !== null) {
    hint.hidden = !state.demoCredentialsVisible;
  }
}

function renderDeploymentReadiness(readiness) {
  const box = $("deploymentReadinessSummary");
  updateLoginCredentialHint(readiness || state.deploymentReadiness);
  if (!box) {
    return;
  }
  box.innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = t("deployment.title");
  const body = document.createElement("span");
  const activeReadiness = readiness || state.deploymentReadiness;
  if (!activeReadiness) {
    body.textContent = t("deployment.signedOut");
    box.append(title, body);
    return;
  }
  state.deploymentReadiness = activeReadiness;
  const summary = activeReadiness.summary || {};
  const checks = activeReadiness.checks || [];
  const statusPrefix = activeReadiness.pilot_ready
    ? `Pilot-ready with ${summary.warn_count || 0} warning(s).`
    : `${summary.fail_count || 0} blocking issue(s), ${summary.warn_count || 0} warning(s).`;
  const notable = checks
    .filter((item) => item.status !== "pass")
    .slice(0, 2)
    .map((item) => item.detail)
    .join(" ");
  body.textContent = notable ? `${statusPrefix} ${notable}` : statusPrefix;
  box.append(title, body);
}

function setDocumentPanelVisibility(visible) {
  const panel = $("documentPanel");
  if (!panel) {
    return;
  }
  panel.hidden = !visible;
  const shell = workspace();
  if (shell) {
    shell.classList.toggle("document-open", visible);
  }
  if (document.body && document.body.classList) {
    document.body.classList.toggle("document-modal-open", visible);
  }
}

function setDocumentPanelStatus(message = "", kind = "idle") {
  const status = $("documentPanelStatus");
  if (!status) {
    return;
  }
  status.textContent = message;
  if (status.dataset) {
    status.dataset.state = kind;
  }
}

function setDocumentPanelControls(enabled) {
  const saveButton = $("documentSaveButton");
  const regenerateButton = $("documentRegenerateButton");
  if (saveButton) saveButton.disabled = !enabled;
  if (regenerateButton) regenerateButton.disabled = !enabled;
}

function invalidateDocumentLoad() {
  state.documentLoadSequence += 1;
  state.documentLoading = false;
  if (state.documentLoadController && typeof state.documentLoadController.abort === "function") {
    state.documentLoadController.abort();
  }
  state.documentLoadController = null;
}

function invalidateSavedRunLoad() {
  state.savedRunLoadSequence += 1;
  if (state.savedRunLoadController && typeof state.savedRunLoadController.abort === "function") {
    state.savedRunLoadController.abort();
  }
  state.savedRunLoadController = null;
}

function invalidateRunRequest() {
  state.runRequestSequence += 1;
  if (state.runRequestController && typeof state.runRequestController.abort === "function") {
    state.runRequestController.abort();
  }
  state.runRequestController = null;
}

function invalidateTrackedLoad(sequenceKey, controllerKey) {
  state[sequenceKey] += 1;
  const controller = state[controllerKey];
  if (controller && typeof controller.abort === "function") {
    controller.abort();
  }
  state[controllerKey] = null;
}

function invalidateCaseListLoad() {
  invalidateTrackedLoad("caseListLoadSequence", "caseListLoadController");
}

function invalidateCaseDetailLoad() {
  invalidateTrackedLoad("caseDetailLoadSequence", "caseDetailLoadController");
}

function invalidateDemoLoad() {
  invalidateTrackedLoad("demoLoadSequence", "demoLoadController");
}

function invalidateGovernanceLoad() {
  invalidateTrackedLoad("governanceLoadSequence", "governanceLoadController");
}

function invalidateOcrRequest() {
  invalidateTrackedLoad("ocrRequestSequence", "ocrRequestController");
}

function setOcrStatus(message = "", kind = "idle") {
  const status = $("ocrStatus");
  if (!status) return;
  status.textContent = message;
  status.dataset.state = kind;
}

function clearOcrDraft({ clearStatus = true } = {}) {
  invalidateOcrRequest();
  state.ocrDraft = null;
  state.ocrOpenedText = "";
  state.ocrOpenedAppended = false;
  const file = $("ocrImageInput");
  if (file) file.value = "";
  const stop = $("ocrStopButton");
  if (stop) stop.hidden = true;
  const panel = $("ocrReviewPanel");
  if (panel) panel.hidden = true;
  const image = $("ocrPreviewImage");
  if (image) image.src = "";
  const link = $("ocrOpenImageLink");
  if (link) {
    link.href = "";
    link.classList.remove("zoomed");
  }
  const zoom = $("ocrZoomButton");
  if (zoom) {
    zoom.textContent = "放大图片";
    zoom.setAttribute("aria-pressed", "false");
  }
  const transcript = $("ocrTranscript");
  if (transcript) {
    transcript.value = "";
    transcript.readOnly = false;
  }
  const confirm = $("ocrConfirmButton");
  if (confirm) {
    confirm.hidden = false;
    confirm.disabled = false;
  }
  const append = $("ocrAppendButton");
  if (append) {
    append.hidden = true;
    append.disabled = false;
  }
  const cancel = $("ocrCancelButton");
  if (cancel) cancel.textContent = "取消";
  if (clearStatus) setOcrStatus();
}

function clearOcrComposerDrafts() {
  state.ocrComposerDrafts.clear();
  state.ocrComposerCaseId = "";
}

let documentImportController = null;
function clearDocumentImport() {
  if (documentImportController) documentImportController.clear();
}

function createDocumentImportController() {
  if (typeof window === "undefined" || !window.WorkbenchDocumentImport) return null;
  return window.WorkbenchDocumentImport.create({
    document,
    getElement: $,
    currentUser: () => state.user,
    currentCaseId: selectedCaseId,
    captureAccountContext,
    isAccountContextCurrent,
    caseGeneration: () => state.caseGeneration,
    fileToBase64,
    getJson,
    postJson,
    appendOcrText,
    loadCaseDetail,
    safeErrorMessage,
    formatBytes,
    clearImageDraft: clearOcrDraft,
  });
}

function switchOcrComposerCase(nextCaseId) {
  if (!state.ocrComposerCaseId && !state.ocrComposerDrafts.size) return;
  const input = $("inputText");
  if (!input) return;
  if (state.ocrComposerCaseId) state.ocrComposerDrafts.set(state.ocrComposerCaseId, input.value);
  input.value = state.ocrComposerDrafts.get(String(nextCaseId || "")) || "";
  state.ocrComposerCaseId = String(nextCaseId || "");
  if (state.continuationController) state.continuationController.clear();
}

function beginAccountTransition() {
  state.accountGeneration += 1;
  clearOcrDraft();
  clearDocumentImport();
  clearOcrComposerDrafts();
  state.deletedCaseIds.clear();
  invalidateRunRequest();
  invalidateSavedRunLoad();
  invalidateDocumentLoad();
  invalidateCaseListLoad();
  invalidateCaseDetailLoad();
  invalidateDemoLoad();
  invalidateGovernanceLoad();
  safeLogoutCleanup(() => {
    if (state.continuationController) state.continuationController.clear();
  });
  return state.accountGeneration;
}

function accountIdentity(user = state.user) {
  if (!user) {
    return "";
  }
  return String(user.id ?? user.username ?? "");
}

function captureAccountContext() {
  return {
    generation: state.accountGeneration,
    identity: accountIdentity(),
    caseGeneration: state.caseGeneration,
  };
}

function isAccountContextCurrent(context) {
  return Boolean(
    context
    && context.generation === state.accountGeneration
    && context.identity === accountIdentity(),
  );
}

function isAbortError(error) {
  return Boolean(error && error.name === "AbortError");
}

function resetCaseActions() {
  ["runButton", "inspectTemplateButton", "draftTemplateButton"].forEach((id) => {
    const button = $(id);
    if (button) button.disabled = false;
  });
  updateCaseActions();
  updateTemplateAvailability();
}

function resetSelectedCaseContext() {
  switchOcrComposerCase(selectedCaseId());
  state.caseGeneration += 1;
  clearOcrDraft();
  clearDocumentImport();
  invalidateRunRequest();
  invalidateSavedRunLoad();
  invalidateCaseDetailLoad();
  clearRunResultState({ clearRequest: true });
  state.conversation = [];
  state.caseId = selectedCaseId();
  clearCaseDetail();
  clearSelectedTemplate();
  state.templateSlots = [];
  $("templatePath").value = "";
  $("templateUpload").value = "";
  if (state.continuationController) state.continuationController.clear();
  renderConversation();
  setTemplateStatus("上传或选择 Word 模板后，可查看字段并起草内容。");
  setStatus(t("status.waiting"), "idle");
  setElementHidden("runErrorNotice", true);
  resetCaseActions();
}

async function changeSelectedCase() {
  resetSelectedCaseContext();
  const accountContext = captureAccountContext();
  try {
    await loadCaseDetail(state.caseId);
  } catch (error) {
    if (isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration) {
      setWorkspaceNotice(safeErrorMessage(error, "个案资料暂时无法加载，请稍后重试。"), "error");
    }
  }
}

function destroyDocumentEditor() {
  if (state.documentEditor && typeof state.documentEditor.destroy === "function") {
    state.documentEditor.destroy();
  }
  state.documentEditor = null;
  state.documentConflict = null;
  const reloadButton = $("documentReloadButton");
  if (reloadButton) reloadButton.hidden = true;
  setDocumentPanelControls(false);
}

function showDocumentMessage(message) {
  const content = $("documentPanelContent");
  if (!content) {
    return;
  }
  clearNode(content);
  const note = document.createElement("p");
  note.className = "document-pending";
  note.textContent = message;
  content.appendChild(note);
}

function resetDocumentPanel() {
  invalidateDocumentLoad();
  destroyDocumentEditor();
  state.documentRunId = "";
  state.documentCaseId = "";
  state.documentArtifactKey = "";
  state.documentPanelClosed = false;
  state.documentDownloadUrl = "";
  const box = $("docxDownloadAction");
  if (box) {
    clearNode(box);
    box.hidden = true;
  }
  const openButton = $("documentOpenButton");
  if (openButton) openButton.hidden = true;
  showDocumentMessage("生成 Word 后，可在这里复核并编辑当前文档。");
  setDocumentPanelStatus();
  setDocumentPanelVisibility(false);
}

function clearRunResultState({ clearRequest = false } = {}) {
  state.lastRunData = null;
  state.runId = null;
  state.structuredOutput = null;
  state.pendingRun = false;
  if (clearRequest) {
    state.lastRequest = null;
  }
  resetDocumentPanel();
  updateTemplateAvailability();
}

function normalizeDocumentRunId(value) {
  const candidate = String(value || "").trim();
  return /^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$/.test(candidate) ? candidate : "";
}

function documentRunIdFromData(data) {
  const direct = normalizeDocumentRunId(data && (data.run_id || (data.docx && data.docx.run_id)));
  return direct;
}

function runReferenceFromData(data) {
  return normalizeDocumentRunId(data && data.run_id);
}

function runLocatorPayload(runReference) {
  const runId = normalizeDocumentRunId(runReference);
  return runId ? { run_id: runId } : {};
}

function renderDocumentDownloadLink(url, filename = "") {
  const box = $("docxDownloadAction");
  if (!box || !url) {
    return;
  }
  clearNode(box);
  const link = document.createElement("a");
  link.className = "download-link";
  link.href = url;
  link.download = "";
  link.textContent = filename
    ? `${t("artifact.downloadWord")} (${filename})`
    : t("artifact.downloadWord");
  box.appendChild(link);
  box.hidden = false;
  state.documentDownloadUrl = url;
}

function triggerDocumentDownload(runId) {
  const url = state.documentDownloadUrl || `/api/documents/download?run_id=${encodeURIComponent(runId)}`;
  if (!document.body || typeof document.body.appendChild !== "function") {
    return { url };
  }
  const link = document.createElement("a");
  link.href = url;
  link.download = "";
  link.hidden = true;
  document.body.appendChild(link);
  link.click();
  if (typeof link.remove === "function") {
    link.remove();
  } else if (link.parentNode) {
    link.parentNode.removeChild(link);
  }
  return { url };
}

function isCurrentDocumentRequest(sequence, runId) {
  return sequence === state.documentLoadSequence && runId === state.documentRunId;
}

function documentConflictNotice({ current, attempted }) {
  state.documentConflict = { current, attempted };
  const reloadButton = $("documentReloadButton");
  if (reloadButton) reloadButton.hidden = false;
  setDocumentPanelStatus("文档已在别处更新。你的当前编辑仍保留；加载最新内容后再继续。", "error");
}

function mountDocumentModule(documentState, runId, data, sequence) {
  const content = $("documentPanelContent");
  const module = typeof window !== "undefined" ? window.WorkbenchDocumentEditor : null;
  if (!content || !module || typeof module.mountDocumentEditor !== "function") {
    showDocumentMessage("Word 文件已经生成。当前环境尚未加载文档编辑模块，可先下载文件。");
    setDocumentPanelStatus("文档编辑模块尚未接通", "error");
    return;
  }
  destroyDocumentEditor();
  clearNode(content);
  const onSave = async ({ document: nextDocument, expectedRevision }) => {
    setDocumentPanelStatus("正在保存当前内容…", "running");
    const payload = await postJson("/api/documents", {
      action: "save",
      run_id: runId,
      revision: expectedRevision,
      expected_revision: expectedRevision,
      document: nextDocument,
    });
    if (!isCurrentDocumentRequest(sequence, runId)) {
      const stale = new Error("Stale document save.");
      stale.name = "AbortError";
      throw stale;
    }
    if (payload.document && payload.document.download_url) {
      renderDocumentDownloadLink(payload.document.download_url, data.docx && data.docx.filename);
    }
    setDocumentPanelStatus("已保存", "success");
    return payload.document;
  };
  const onRegenerate = async ({ document: nextDocument, expectedRevision }) => {
    setDocumentPanelStatus("正在用当前内容重新生成 Word…", "running");
    const payload = await postJson("/api/documents", {
      action: "regenerate",
      run_id: runId,
      revision: expectedRevision,
      expected_revision: expectedRevision,
      confirm_overwrite: true,
      document: nextDocument,
    });
    if (!isCurrentDocumentRequest(sequence, runId)) {
      const stale = new Error("Stale document regeneration.");
      stale.name = "AbortError";
      throw stale;
    }
    if (payload.document) {
      if (payload.document.download_url) {
        renderDocumentDownloadLink(payload.document.download_url, data.docx && data.docx.filename);
      }
    }
    const rendered = payload.render && payload.render.status === "PASS";
    setDocumentPanelStatus(
      rendered ? "Word 已按当前内容重新生成" : "当前文本已保留，但 Word 暂未重新生成。",
      rendered ? "success" : "error",
    );
    return payload;
  };
  state.documentEditor = module.mountDocumentEditor(content, {
    document: documentState,
    autoSaveMs: 800,
    onSave,
    onRegenerate,
    onDownload: () => Promise.resolve(triggerDocumentDownload(runId)),
    onConflict: documentConflictNotice,
    onError: (error) => {
      if (error && error.name === "AbortError") {
        return;
      }
      setDocumentPanelStatus("文档操作没有完成，请稍后重试。", "error");
    },
    confirm: () => window.confirm("重新生成会覆盖当前可下载的 Word 文件，是否继续？"),
  });
  setDocumentPanelControls(true);
  setDocumentPanelStatus("当前文档已加载", "success");
}

async function loadDocumentModule(runId, data, artifactKey) {
  const module = typeof window !== "undefined" ? window.WorkbenchDocumentEditor : null;
  if (!module || typeof module.mountDocumentEditor !== "function") {
    state.documentRunId = runId;
    showDocumentMessage("Word 文件已经生成。当前环境尚未加载文档编辑模块，可先下载文件。");
    setDocumentPanelStatus("文档编辑模块尚未接通", "error");
    return;
  }
  invalidateDocumentLoad();
  const sequence = state.documentLoadSequence;
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.documentLoadController = controller;
  state.documentRunId = runId;
  state.documentLoading = true;
  showDocumentMessage("正在加载可编辑文档…");
  setDocumentPanelStatus("正在加载", "running");
  try {
    const payload = await getJson(`/api/documents?run_id=${encodeURIComponent(runId)}`, {
      signal: controller && controller.signal,
    });
    if (!isCurrentDocumentRequest(sequence, runId) || artifactKey !== state.documentArtifactKey) {
      return;
    }
    if (payload.document && payload.document.download_url) {
      renderDocumentDownloadLink(payload.document.download_url, data.docx && data.docx.filename);
    }
    mountDocumentModule(payload.document, runId, data, sequence);
  } catch (error) {
    if (!isCurrentDocumentRequest(sequence, runId) || error && error.name === "AbortError") {
      return;
    }
    const unavailable = error && error.status === 404
      ? "Word 可以下载，但当前可编辑文档状态尚未建立。"
      : "文档暂时无法加载，可先下载 Word 后重试。";
    showDocumentMessage(unavailable);
    setDocumentPanelStatus(unavailable, "error");
    const reloadButton = $("documentReloadButton");
    if (reloadButton) reloadButton.hidden = false;
  } finally {
    if (isCurrentDocumentRequest(sequence, runId)) {
      state.documentLoading = false;
      state.documentLoadController = null;
    }
  }
}

function reloadCurrentDocument() {
  if (state.documentConflict && state.documentEditor) {
    if (!window.confirm("加载最新内容会替换当前未保存的编辑，是否继续？")) {
      return;
    }
    state.documentEditor.setDocument(state.documentConflict.current);
    if (state.documentConflict.current.download_url) {
      renderDocumentDownloadLink(
        state.documentConflict.current.download_url,
        state.lastRunData && state.lastRunData.docx && state.lastRunData.docx.filename,
      );
    }
    state.documentConflict = null;
    const reloadButton = $("documentReloadButton");
    if (reloadButton) reloadButton.hidden = true;
    setDocumentPanelStatus("已加载最新内容", "success");
    return;
  }
  if (state.documentRunId && state.lastRunData && state.documentArtifactKey) {
    const reloadButton = $("documentReloadButton");
    if (reloadButton) reloadButton.hidden = true;
    loadDocumentModule(state.documentRunId, state.lastRunData, state.documentArtifactKey);
  }
}

function renderWordDownloadAction(data) {
  const box = $("docxDownloadAction");
  if (!box) {
    return;
  }
  const artifact = data && data.docx;
  if (!artifact || !artifact.download_url) {
    resetDocumentPanel();
    return;
  }
  const openButton = $("documentOpenButton");
  if (openButton) openButton.hidden = false;
  const runId = documentRunIdFromData(data);
  const artifactKey = `${runId}|${artifact.download_url}`;
  const isNewArtifact = artifactKey !== state.documentArtifactKey;
  renderDocumentDownloadLink(artifact.download_url, artifact.filename);
  if (isNewArtifact) {
    invalidateDocumentLoad();
    destroyDocumentEditor();
    state.documentArtifactKey = artifactKey;
    state.documentRunId = runId;
    state.documentCaseId = selectedCaseId();
    state.documentPanelClosed = false;
    if (runId) {
      loadDocumentModule(runId, data, artifactKey);
    } else {
      showDocumentMessage("Word 文件已经生成，但这次运行缺少可编辑文档标识，可先下载文件。");
      setDocumentPanelStatus("缺少文档标识", "error");
    }
  }
  setDocumentPanelVisibility(!state.documentPanelClosed);
}

function updateRunResult(data) {
  state.lastRunData = data || null;
  state.runId = runReferenceFromData(data) || null;
  state.structuredOutput = data.structured_output || null;
  state.pendingRun = false;
  removePendingConversationMessage();

  renderWordDownloadAction(data);
  if (data.clean_output) {
    appendConversationMessage("assistant", data.clean_output);
  } else {
    renderConversation();
  }
  setElementHidden("runErrorNotice", true);
  setRetryVisibility(false);
  updateTemplateAvailability();
}

function renderCaseUploads(uploads) {
  const summary = $("caseUploadsSummary");
  const list = $("caseUploadsList");
  clearNode(list);
  if (!uploads.length) {
    summary.innerHTML = "<strong>关联文件</strong><span>这个个案还没有关联文件。</span>";
    addStackPlaceholder("caseUploadsList", "上传的 Word 模板和材料会显示在这里。");
    return;
  }

  summary.innerHTML = `<strong>关联文件</strong><span>这个个案有 ${uploads.length} 个关联文件。</span>`;
  uploads.forEach((upload) => {
    const item = document.createElement("div");
    item.className = "stack-item";
    const title = document.createElement("strong");
    title.textContent = upload.original_name;
    const meta = document.createElement("span");
    const sizeKb = Math.max(1, Math.round((upload.size_bytes || 0) / 1024));
    const uploadKind = upload.purpose === "ocr_source" ? "图片与转写" : upload.purpose === "document_source" ? "Word / PDF 材料" : upload.purpose === "template" ? "Word 模板" : "关联文件";
    meta.textContent = `${uploadKind}｜${formatTimestamp(upload.created_at)}｜${sizeKb} KB`;
    item.append(title, meta);
    const uploadLink = createDownloadLink(upload.download_url, "下载");
    if (uploadLink) {
      item.appendChild(uploadLink);
    }
    if (upload.purpose === "ocr_source") {
      const openButton = createActionButton("查看图片与转写", () => openOcrMaterial(upload.id));
      openButton.dataset.ocrOpenId = String(upload.id);
      item.appendChild(openButton);
      const appendButton = createActionButton("追加到输入区", () => appendSavedOcrMaterial(upload.id));
      appendButton.dataset.ocrAppendId = String(upload.id);
      item.appendChild(appendButton);
    } else if (upload.purpose === "document_source") {
      const openButton = createActionButton("查看文档与文字", () => documentImportController?.openMaterial(upload.id));
      openButton.dataset.documentOpenId = String(upload.id);
      item.appendChild(openButton);
      const appendButton = createActionButton("追加到输入区", () => documentImportController?.appendSavedMaterial(upload.id));
      appendButton.dataset.documentAppendId = String(upload.id);
      item.appendChild(appendButton);
    } else if (upload.purpose === "template") {
      item.appendChild(
        createActionButton("用作模板", () => {
          setSelectedTemplate(
            upload.template_ref || "",
            upload.original_name,
            `当前模板已设为 ${upload.original_name}。`,
          );
        }),
      );
    }
    list.appendChild(item);
  });
}

function renderCaseActivity(entries) {
  const list = $("caseActivityList");
  clearNode(list);
  if (!entries.length) {
    addStackPlaceholder("caseActivityList", "运行、模板操作和上传记录会按时间倒序显示在这里。");
    return;
  }

  entries.forEach((entry) => {
    const item = document.createElement("div");
    item.className = "stack-item";
    const title = document.createElement("strong");
    title.textContent = actionLabel(entry.action);
    const meta = document.createElement("time");
    meta.textContent = formatTimestamp(entry.timestamp || entry.created_at);
    const detail = document.createElement("span");
    const details = entry.details || {};
    detail.textContent =
      details.workflow
        ? `${workflowLabel(details.workflow)}｜${details.status || "已完成"}`
        : details.original_name
          ? `文件：${details.original_name}`
          : details.title || "最近活动";
    item.append(title, meta, detail);
    const runReference = runReferenceFromData(details);
    if (runReference) {
      item.appendChild(createActionButton("打开结果", () => openSavedRun(runReference)));
    }
    if (details.download_url) {
      const activityLink = createDownloadLink(details.download_url, "下载");
      if (activityLink) {
        item.appendChild(activityLink);
      }
    } else if (details.download_files && typeof details.download_files === "object") {
      Object.entries(details.download_files).forEach(([key, url]) => {
        const label = key === "docx" ? "下载 Word" : "下载模板结果";
        const activityLink = createDownloadLink(url, label);
        if (activityLink) {
          item.appendChild(activityLink);
        }
      });
    }
    list.appendChild(item);
  });
}

function ensureSavedRunsSection() {
  if ($("runArtifactList")) {
    return $("runArtifactList");
  }
  const activitySection = $("caseActivityList") && $("caseActivityList").closest(".soft-section");
  if (!activitySection || !activitySection.parentNode) {
    return null;
  }
  const section = document.createElement("div");
  section.className = "soft-section";
  section.innerHTML = [
    '<div class="section-title">',
    "<strong>已保存运行</strong>",
    "<span>重新打开这个个案的历史输出和 Word 文件。</span>",
    "</div>",
    '<div id="runArtifactList" class="stack-list muted-list"></div>',
  ].join("");
  activitySection.parentNode.insertBefore(section, activitySection);
  return $("runArtifactList");
}

function renderSavedRuns(runs) {
  const list = ensureSavedRunsSection();
  if (!list) {
    return;
  }
  clearNode(list);
  if (!runs.length) {
    addStackPlaceholder("runArtifactList", "已保存的工作流和模板运行会显示在这里，方便重新打开。");
    return;
  }

  runs.forEach((run) => {
    const item = document.createElement("div");
    item.className = "stack-item";
    const title = document.createElement("strong");
    title.textContent = `${workflowLabel(run.workflow)}｜已保存结果`;
    const meta = document.createElement("span");
    const fileCount = Array.isArray(run.available_files) ? run.available_files.length : 0;
    meta.textContent = `${formatTimestamp(run.created_at)}｜${fileCount} 个产物`;
    item.append(title, meta);
    const runReference = runReferenceFromData(run);
    if (runReference) {
      item.appendChild(createActionButton("打开结果", () => openSavedRun(runReference)));
    }
    if (run.download_files && run.download_files.docx) {
      item.appendChild(createDownloadLink(run.download_files.docx, "下载 Word"));
    }
    list.appendChild(item);
  });
}

function renderCaseDetail(payload) {
  state.caseDetail = payload;
  const caseRecord = payload.case;
  setCaseContext(caseRecord);
  $("caseNotesInput").value = caseRecord.notes || "";
  $("caseSummary").innerHTML = "";
  const title = document.createElement("strong");
  title.textContent = caseRecord.title;
  const body = document.createElement("span");
  body.textContent = caseRecord.client_code
    ? `编号 ${caseRecord.client_code}｜${payload.uploads.length} 个文件｜${payload.recent_runs.length} 条最近记录`
    : `${payload.uploads.length} 个文件｜${payload.recent_runs.length} 条最近记录`;
  $("caseSummary").append(title, body);
  renderCaseUploads(payload.uploads || []);
  renderSavedRuns(payload.run_artifacts || []);
  renderCaseActivity(payload.recent_runs || []);
  updateCaseActions();
}

function clearCaseDetail() {
  state.caseDetail = null;
  setCaseContext(null);
  $("caseNotesInput").value = "";
  $("caseSummary").innerHTML = "<strong>当前个案</strong><span>尚未选择个案。</span>";
  $("caseUploadsSummary").innerHTML = "<strong>关联文件</strong><span>选择个案后查看上传的模板和材料。</span>";
  renderCaseExportSummary(null);
  renderWorkspaceBackupSummary(null);
  addStackPlaceholder("caseUploadsList", "上传的 Word 模板和材料会显示在这里。");
  ensureSavedRunsSection();
  addStackPlaceholder("runArtifactList", "已保存的工作流和模板运行会显示在这里，方便重新打开。");
  addStackPlaceholder("caseActivityList", "运行、模板操作和上传记录会按时间倒序显示在这里。");
  updateCaseActions();
}

function showRunError(error, {
  retry = Boolean(state.lastRequest),
  fallback = "这次生成没有完成。请检查材料后重试，已输入的内容仍保留在输入区。",
} = {}) {
  const safeMessage = userFacingError(error, fallback);
  const errorNotice = $("runErrorNotice");
  if (errorNotice) {
    errorNotice.textContent = safeMessage;
    errorNotice.hidden = false;
  }
  setRetryVisibility(retry);
  renderConversation();
}

function appendTemplateDownload(url, label = "下载模板结果") {
  const box = $("templateSummary");
  const link = createDownloadLink(url, label);
  if (box && link) {
    box.appendChild(link);
  }
}

function updateTemplateResult(data) {
  const runReference = runReferenceFromData(data);
  if (runReference) {
    state.runId = runReference;
  }
  setTemplateStatus(formatReportSummary(data.report), "模板处理完成");
  const downloads = data && data.download_urls && typeof data.download_urls === "object"
    ? data.download_urls
    : {};
  appendTemplateDownload(data && data.download_url, "下载模板结果");
  if (!data?.download_url) {
    appendTemplateDownload(downloads.filled_template || downloads.docx, "下载模板结果");
  }
  updateTemplateAvailability();
}

function templatePayloadBase() {
  syncTemplateSelectionFromInput();
  return {
    template_path: $("templatePath").value.trim(),
    template_ref: state.selectedTemplateRef || undefined,
    llm_map: $("templateLlmMapToggle").checked,
  };
}

function currentRunRequest(input) {
  return {
    workflow: state.workflow,
    input,
    structured: true,
    render_docx: $("docxToggle").checked,
    dry_run: false,
    output_style: $("outputStyleSelect").value,
    custom_output_style: $("outputCustomStyle").value.trim(),
    case_id: selectedCaseId(),
  };
}

async function runAgent(requestOverride = null) {
  const input = requestOverride ? String(requestOverride.input || "").trim() : $("inputText").value.trim();
  if (!input) {
    setStatus("需要输入", "error");
    showRunError("Input is required.", { retry: false });
    return;
  }

  const request = requestOverride || currentRunRequest(input);
  invalidateRunRequest();
  const requestSequence = state.runRequestSequence;
  invalidateSavedRunLoad();
  clearRunResultState();
  state.lastRequest = request;
  state.pendingRun = true;
  setElementHidden("runErrorNotice", true);
  setRetryVisibility(false);
  appendConversationMessage("user", input);
  appendConversationMessage("assistant", "正在整理你的材料", { pending: true });
  setStatus("正在生成", "running");
  $("runButton").disabled = true;
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.runRequestController = controller;

  try {
    const data = await postJson("/api/run", request, { signal: controller && controller.signal });
    if (requestSequence !== state.runRequestSequence) {
      return;
    }
    if (data && data.status === "error") {
      const responseError = new Error("The run returned an error response.");
      responseError.code = data.code || "run_failed";
      responseError.status = Number(data.status_code || data.http_status || 400);
      responseError.data = data;
      throw responseError;
    }
    updateRunResult(data);
    if (selectedCaseId()) {
      await loadCaseDetail(selectedCaseId());
    }
    if (requestSequence !== state.runRequestSequence) return;
    setStatus(data.status === "success" ? "已完成" : data.status || "已处理", data.status === "error" ? "error" : "success");
  } catch (error) {
    if (requestSequence !== state.runRequestSequence) {
      return;
    }
    clearRunResultState();
    removePendingConversationMessage();
    setStatus("生成失败", "error");
    showRunError(error);
  } finally {
    if (requestSequence === state.runRequestSequence) {
      state.runRequestController = null;
      $("runButton").disabled = false;
    }
  }
}

async function retryRun() {
  if (!state.lastRequest) {
    return;
  }
  $("inputText").value = state.lastRequest.input || $("inputText").value;
  await runAgent({ ...state.lastRequest });
}

async function draftTemplate() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const templatePath = $("templatePath").value.trim();
  const rawInput = $("inputText").value.trim();
  if (!templatePath) {
    setTemplateStatus("请先输入或上传一个 Word 模板。", "无法起草模板");
    return;
  }
  if (!rawInput) {
    setTemplateStatus("请先在输入区填写去标识化的咨询材料。", "无法起草模板");
    return;
  }

  $("draftTemplateButton").disabled = true;
  $("fillTemplateButton").disabled = true;
  setTemplateStatus("正在理解模板并起草字段内容…", "正在起草模板");

  try {
    const data = await postJson("/api/draft-template", {
      ...templatePayloadBase(),
      raw_input: rawInput,
      style: $("styleSelect").value,
      custom_style: $("customStyle").value.trim(),
      existing_content_policy: $("existingPolicy").value,
      ...runLocatorPayload(state.runId),
      case_id: selectedCaseId(),
    });
    if (!isCurrent()) return;
    updateTemplateResult(data);
    if (selectedCaseId()) {
      await loadCaseDetail(selectedCaseId());
      if (!isCurrent()) return;
    }
  } catch (error) {
    if (!isCurrent()) return;
    setTemplateStatus(safeErrorMessage(error, "模板起草没有完成，请稍后重试。"), "模板起草失败");
  } finally {
    if (isCurrent()) {
      $("draftTemplateButton").disabled = false;
      updateTemplateAvailability();
    }
  }
}

async function inspectTemplate() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const templatePath = $("templatePath").value.trim();
  if (!templatePath) {
    setTemplateStatus("请先输入或上传一个 Word 模板。", "无法查看字段");
    return;
  }

  $("inspectTemplateButton").disabled = true;
  setTemplateStatus("正在扫描模板字段…", "模板字段");

  try {
    const data = await postJson("/api/inspect-template", templatePayloadBase());
    if (!isCurrent()) return;
    state.templateSlots = data.slots || [];
    setTemplateStatus(formatTemplateSummary(data), "模板字段");
  } catch (error) {
    if (!isCurrent()) return;
    state.templateSlots = [];
    setTemplateStatus(safeErrorMessage(error, "模板字段扫描没有完成，请稍后重试。"), "模板字段扫描失败");
  } finally {
    if (isCurrent()) {
      $("inspectTemplateButton").disabled = false;
    }
  }
}

async function fillTemplateFromStructured() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const templatePath = $("templatePath").value.trim();
  if (!canFillFromStructured()) {
    setTemplateStatus("请先生成包含结构化结果的工作流，或使用上方的智能起草。", "无法填充模板");
    return;
  }
  if (!templatePath) {
    setTemplateStatus("请先输入或上传一个 Word 模板。", "无法填充模板");
    return;
  }

  $("fillTemplateButton").disabled = true;
  setTemplateStatus("正在用结构化结果填充模板…", "正在填充模板");

  try {
    const data = await postJson("/api/fill-template", {
      ...runLocatorPayload(state.runId),
      ...templatePayloadBase(),
    });
    if (!isCurrent()) return;
    updateTemplateResult(data);
    if (selectedCaseId()) {
      await loadCaseDetail(selectedCaseId());
      if (!isCurrent()) return;
    }
  } catch (error) {
    if (!isCurrent()) return;
    setTemplateStatus(safeErrorMessage(error, "模板填充没有完成，请稍后重试。"), "模板填充失败");
  } finally {
    if (isCurrent()) {
      updateTemplateAvailability();
    }
  }
}

async function openSavedRun(runReference) {
  if (!runReference) {
    return;
  }
  invalidateRunRequest();
  invalidateSavedRunLoad();
  const sequence = state.savedRunLoadSequence;
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.savedRunLoadController = controller;
  clearRunResultState({ clearRequest: true });
  setStatus("Loading saved run", "running");
  try {
    const data = await postJson("/api/runs", {
      action: "detail",
      ...runLocatorPayload(runReference),
    }, { signal: controller && controller.signal });
    if (sequence !== state.savedRunLoadSequence) {
      return;
    }
    state.conversation = [];
    state.lastRequest = null;
    updateRunResult(data);
    appendConversationMessage("assistant", "这是从个案历史重新打开的结果。请继续复核下方内容。", { pending: false });
    setWorkspaceNotice(`已重新打开${data.run_name ? `：${data.run_name}` : "保存的结果"}。`, "success");
    setStatus("已重新打开", "success");
  } catch (error) {
    if (sequence !== state.savedRunLoadSequence || error && error.name === "AbortError") {
      return;
    }
    setStatus("打开失败", "error");
    showRunError(error, { fallback: "保存的结果暂时无法打开，请稍后重试。" });
  } finally {
    if (sequence === state.savedRunLoadSequence) {
      state.savedRunLoadController = null;
    }
  }
}

async function submitAuthForm(event) {
  event.preventDefault();
  let authGeneration = beginAccountTransition();
  const signupMode = state.authMode === "signup";
  $("loginMessage").textContent = signupMode ? t("auth.pending.signup") : t("auth.pending.login");
  try {
    const data = await postJson(signupMode ? "/api/signup" : "/api/login", {
      username: $("loginUsername").value.trim(),
      password: $("loginPassword").value,
      password_confirm: $("signupPasswordConfirm").value,
      invite_code: $("signupInviteCode").value.trim(),
    });
    if (authGeneration !== state.accountGeneration) {
      return;
    }
    clearLogoutLocalState();
    authGeneration = state.accountGeneration;
    state.user = data.user;
    applyAuthConfig(data.auth_config || state.authConfig);
    state.workspacePolicy = data.workspace_policy || state.workspacePolicy;
    state.deploymentReadiness = data.deployment_readiness || state.deploymentReadiness;
    renderDeploymentReadiness(state.deploymentReadiness);
    renderAccountSummary(state.user);
    localStorage.setItem(LOGIN_USERNAME_KEY, data.user.username);
    hideLogin();
    await Promise.all([loadCases(), loadDemoCatalog(), refreshWorkspaceGovernance()]);
    if (authGeneration !== state.accountGeneration) {
      return;
    }
    setWorkspaceNotice(t("auth.signedInAs", { username: data.user.username }), "success");
  } catch (error) {
    if (authGeneration !== state.accountGeneration || isAbortError(error)) {
      return;
    }
    $("loginMessage").textContent = safeErrorMessage(error, "登录没有完成，请检查账号后重试。");
  }
}

function primeLoginForm() {
  $("loginUsername").value = localStorage.getItem(LOGIN_USERNAME_KEY) || "";
  $("loginPassword").value = "";
  $("signupPasswordConfirm").value = "";
  $("signupInviteCode").value = "";
  setAuthMode("login");
}

function safeLogoutCleanup(task) {
  try {
    task();
  } catch (_error) {
    // A stale DOM node must not stop the remaining account isolation cleanup.
  }
}

function clearLogoutLocalState() {
  safeLogoutCleanup(() => beginAccountTransition());
  safeLogoutCleanup(() => destroyDocumentEditor());

  // Keep the state reset independent from DOM rendering or editor teardown.
  state.user = null;
  state.workflow = "AUTO";
  state.caseId = "";
  state.conversation = [];
  state.templateSlots = [];
  state.selectedTemplateRef = "";
  state.selectedTemplateLabel = "";
  state.caseDetail = null;
  state.demoCatalog = null;
  state.workspaceGovernance = null;
  state.deploymentReadiness = null;
  state.workspacePolicy = { ...DEFAULT_WORKSPACE_POLICY };
  state.authConfig = { signup_enabled: false, invite_required: false };
  state.authMode = "login";
  state.demoCredentialsVisible = null;
  state.continuationRequestSerial = 0;
  state.lastRunData = null;
  state.runId = null;
  state.structuredOutput = null;
  state.pendingRun = false;
  state.lastRequest = null;
  state.documentEditor = null;
  state.documentConflict = null;
  state.documentLoadController = null;
  state.documentLoading = false;
  state.documentRunId = "";
  state.documentCaseId = "";
  state.documentArtifactKey = "";
  state.documentPanelClosed = false;
  state.documentDownloadUrl = "";
  state.savedRunLoadController = null;
  state.runRequestController = null;
  state.caseListLoadController = null;
  state.caseDetailLoadController = null;
  state.demoLoadController = null;
  state.governanceLoadController = null;

  safeLogoutCleanup(() => {
    const caseSelect = $("caseSelect");
    if (caseSelect) {
      caseSelect.innerHTML = '<option value="">未选择个案</option>';
      caseSelect.value = "";
    }
  });
  safeLogoutCleanup(() => {
    [
      "inputText",
      "caseTitleInput",
      "clientCodeInput",
      "caseNotesInput",
      "templatePath",
      "customStyle",
      "outputCustomStyle",
      "templateUpload",
      "workspaceBackupUpload",
      "accountCurrentPassword",
      "accountNewPassword",
      "accountNewPasswordConfirm",
      "loginUsername",
      "loginPassword",
      "signupPasswordConfirm",
      "signupInviteCode",
    ].forEach((id) => {
      const field = $(id);
      if (field) field.value = "";
    });
  });
  safeLogoutCleanup(() => {
    if ($("styleSelect")) $("styleSelect").value = "professional_concise";
    if ($("existingPolicy")) $("existingPolicy").value = "merge";
    if ($("templateLlmMapToggle")) $("templateLlmMapToggle").checked = true;
    if ($("docxToggle")) $("docxToggle").checked = false;
    if ($("completionEnabled")) $("completionEnabled").checked = true;
  });
  safeLogoutCleanup(() => {
    if ($("completionStatus")) $("completionStatus").textContent = "";
    if ($("completionGhost")) {
      $("completionGhost").textContent = "";
      $("completionGhost").hidden = true;
    }
    if ($("undoContinuationButton")) $("undoContinuationButton").hidden = true;
  });
  safeLogoutCleanup(() => {
    if (state.continuationController && typeof state.continuationController.setEnabled === "function") {
      state.continuationController.setEnabled(true);
    }
  });
  safeLogoutCleanup(() => {
    if ($("loginCredentialHint")) $("loginCredentialHint").hidden = false;
  });
  safeLogoutCleanup(() => localStorage.removeItem(LOGIN_USERNAME_KEY));
  safeLogoutCleanup(() => clearCaseDetail());
  safeLogoutCleanup(() => clearDemoCatalog());
  safeLogoutCleanup(() => renderAccountSummary(null));
  safeLogoutCleanup(() => renderWorkspaceGovernance(null));
  safeLogoutCleanup(() => renderDeploymentReadiness(null));
  safeLogoutCleanup(() => setTemplateStatus("上传或选择 Word 模板后，可查看字段并起草内容。"));
  safeLogoutCleanup(() => setWorkspaceNotice(""));
  safeLogoutCleanup(() => setStatus(t("status.waiting"), "idle"));
  safeLogoutCleanup(() => { $("runButton").disabled = false; });
  safeLogoutCleanup(() => {
    ["createCaseButton", "inspectTemplateButton", "draftTemplateButton", "exportWorkspaceButton", "restoreWorkspaceButton", "pruneWorkspaceButton", "resetWorkspaceButton", "changePasswordButton"].forEach((id) => {
      const button = $(id);
      if (button) button.disabled = false;
    });
  });
  safeLogoutCleanup(() => setElementHidden("runErrorNotice", true));
  safeLogoutCleanup(() => setRetryVisibility(false));
  safeLogoutCleanup(() => {
    const content = $("documentPanelContent");
    if (content) clearNode(content);
  });
  safeLogoutCleanup(() => setDocumentPanelStatus());
  safeLogoutCleanup(() => setDocumentPanelControls(false));
  safeLogoutCleanup(() => updateTemplateAvailability());
  safeLogoutCleanup(() => {
    const downloadBox = $("docxDownloadAction");
    if (downloadBox) {
      downloadBox.hidden = true;
      clearNode(downloadBox);
    }
    const openButton = $("documentOpenButton");
    if (openButton) openButton.hidden = true;
    const reloadButton = $("documentReloadButton");
    if (reloadButton) reloadButton.hidden = true;
  });
  safeLogoutCleanup(() => {
    const documentPanel = $("documentPanel");
    if (documentPanel) documentPanel.hidden = true;
  });
  safeLogoutCleanup(() => setDocumentPanelVisibility(false));
  safeLogoutCleanup(() => renderConversation());
}

async function logout() {
  clearLogoutLocalState();
  const accountContext = captureAccountContext();
  safeLogoutCleanup(() => showLogin(t("auth.signedOut")));
  try {
    await postJson("/api/logout", {});
  } catch (error) {
    if (!isAccountContextCurrent(accountContext)) return;
    safeLogoutCleanup(() => showLogin(safeErrorMessage(error, "退出登录请求未完成，本地工作台已清理。")));
  }
}

async function checkSession() {
  let authGeneration = beginAccountTransition();
  try {
    const introPending = shouldShowIntro();
    const data = await getJson("/api/session");
    if (authGeneration !== state.accountGeneration) {
      return;
    }
    clearLogoutLocalState();
    authGeneration = state.accountGeneration;
    applyAuthConfig(data.auth_config || {});
    state.workspacePolicy = data.workspace_policy || state.workspacePolicy;
    state.deploymentReadiness = data.deployment_readiness || null;
    renderDeploymentReadiness(state.deploymentReadiness);
    if (data.authenticated) {
      state.user = data.user;
      hideIntro();
      renderAccountSummary(state.user);
      localStorage.setItem(LOGIN_USERNAME_KEY, data.user.username);
      hideLogin();
      await Promise.all([loadCases(), loadDemoCatalog(), refreshWorkspaceGovernance()]);
      if (authGeneration !== state.accountGeneration) {
        return;
      }
      setWorkspaceNotice(t("auth.signedInAs", { username: data.user.username }), "success");
    } else if (introPending) {
      showIntro();
    } else {
      renderAccountSummary(null);
      clearDemoCatalog();
      renderWorkspaceGovernance(null);
      showLogin();
    }
  } catch (error) {
    if (authGeneration !== state.accountGeneration || isAbortError(error)) {
      return;
    }
    clearLogoutLocalState();
    authGeneration = state.accountGeneration;
    showLogin(safeErrorMessage(error, "登录状态暂时无法确认，请稍后重试。"));
  }
}

function renderCases(cases) {
  const select = $("caseSelect");
  const current = select.value;
  select.innerHTML = '<option value="">未选择个案</option>';
  cases.forEach((caseItem) => {
    if (state.deletedCaseIds.has(String(caseItem.id))) return;
    const option = document.createElement("option");
    option.value = String(caseItem.id);
    option.textContent = caseItem.client_code ? `${caseItem.title} (${caseItem.client_code})` : caseItem.title;
    select.appendChild(option);
  });
  if ([...select.options].some((option) => option.value === current)) {
    select.value = current;
  }
  state.caseId = select.value;
  if (current !== select.value) resetSelectedCaseContext();
  updateCaseActions();
}

async function loadCases() {
  invalidateCaseListLoad();
  const sequence = state.caseListLoadSequence;
  const accountContext = captureAccountContext();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.caseListLoadController = controller;
  const isCurrent = () => (
    sequence === state.caseListLoadSequence
    && isAccountContextCurrent(accountContext)
  );
  try {
    const data = await postJson("/api/cases", {}, { signal: controller && controller.signal });
    if (!isCurrent()) {
      return;
    }
    renderCases(data.cases || []);
    if (state.caseId) {
      await loadCaseDetail(state.caseId);
    } else if (isCurrent()) {
      clearCaseDetail();
    }
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) {
      return;
    }
    throw error;
  } finally {
    if (sequence === state.caseListLoadSequence) {
      state.caseListLoadController = null;
    }
  }
}

async function loadCaseDetail(caseId = selectedCaseId()) {
  invalidateCaseDetailLoad();
  const normalizedCaseId = String(caseId || "");
  if (!normalizedCaseId) {
    clearCaseDetail();
    return;
  }
  const sequence = state.caseDetailLoadSequence;
  const accountContext = captureAccountContext();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.caseDetailLoadController = controller;
  const isCurrent = () => (
    sequence === state.caseDetailLoadSequence
    && isAccountContextCurrent(accountContext)
    && String(selectedCaseId()) === normalizedCaseId
    && String(state.caseId) === normalizedCaseId
  );
  try {
    const data = await postJson(
      "/api/cases",
      {
        action: "detail",
        case_id: normalizedCaseId,
      },
      { signal: controller && controller.signal },
    );
    if (!isCurrent()) {
      return;
    }
    renderCaseDetail(data);
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) {
      return;
    }
    throw error;
  } finally {
    if (sequence === state.caseDetailLoadSequence) {
      state.caseDetailLoadController = null;
    }
  }
}

async function createCase() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  const title = $("caseTitleInput").value.trim();
  if (!title) {
    setWorkspaceNotice("请先输入个案标题。", "error");
    return;
  }
  try {
    const data = await postJson("/api/cases", {
      action: "create",
      title,
      client_code: $("clientCodeInput").value.trim(),
    });
    if (!isCurrent()) return;
    await loadCases();
    if (!isCurrent()) return;
    $("caseSelect").value = String(data.case.id);
    await changeSelectedCase();
    if (!isCurrent()) return;
    $("caseTitleInput").value = "";
    $("clientCodeInput").value = "";
    setWorkspaceNotice("个案已创建。", "success");
  } catch (error) {
    if (isCurrent()) setWorkspaceNotice(safeErrorMessage(error, "个案创建没有完成，请稍后重试。"), "error");
  }
}

async function saveCaseNotes() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const caseId = selectedCaseId();
  if (!caseId) {
    setWorkspaceNotice("请先选择个案，再保存笔记。", "error");
    return;
  }
  const caseRecord = selectedCaseRecord();
  if (!caseRecord) {
    setWorkspaceNotice("当前个案资料仍在加载，请稍后再保存。", "error");
    return;
  }
  try {
    const payload = await postJson("/api/cases", {
      action: "update",
      case_id: caseId,
      title: caseRecord.title,
      client_code: caseRecord.client_code || "",
      notes: $("caseNotesInput").value.trim(),
    });
    if (!isCurrent()) return;
    await loadCaseDetail(caseId);
    if (!isCurrent()) return;
    setWorkspaceNotice(`已保存${payload.case.title}的个案笔记。`, "success");
  } catch (error) {
    if (isCurrent()) setWorkspaceNotice(safeErrorMessage(error, "个案笔记保存没有完成，请稍后重试。"), "error");
  }
}

async function exportCasePackage() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const caseId = selectedCaseId();
  if (!caseId) {
    setWorkspaceNotice("请先选择个案，再导出个案资料。", "error");
    return;
  }
  $("exportCaseButton").disabled = true;
  setWorkspaceNotice("正在整理个案资料…", "running");
  try {
    const payload = await postJson("/api/cases", {
      action: "export",
      case_id: caseId,
    });
    if (!isCurrent()) return;
    renderCaseExportSummary(payload);
    if (selectedCaseId()) {
      await loadCaseDetail(selectedCaseId());
      if (!isCurrent()) return;
    }
    setWorkspaceNotice("个案资料已导出。", "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "个案资料导出没有完成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      $("exportCaseButton").disabled = false;
    }
  }
}

async function deleteCase() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const caseId = selectedCaseId();
  if (!caseId) {
    setWorkspaceNotice("请先选择要删除的个案。", "error");
    return;
  }
  const caseName = selectedCaseTitle() || "this case";
  if (
    !window.confirm(
      `Delete ${caseName}? This removes its notes, uploads, saved runs, and case-specific activity from this account.`,
    )
  ) {
    return;
  }
  const deleteButton = ensureDeleteCaseButton();
  if (deleteButton) {
    deleteButton.disabled = true;
  }
  setWorkspaceNotice("正在删除个案及其关联资料…", "running");
  try {
    const payload = await postJson("/api/cases", {
      action: "delete",
      case_id: caseId,
    });
    if (!isAccountContextCurrent(accountContext)) return;
    const deletedIsSelected = String(selectedCaseId()) === String(caseId);
    const deletedOwnsComposer = state.ocrComposerCaseId === String(caseId);
    state.deletedCaseIds.add(String(caseId));
    state.ocrComposerDrafts.delete(String(caseId));
    if (deletedIsSelected || deletedOwnsComposer) {
      state.ocrComposerCaseId = "";
      $("inputText").value = "";
      clearOcrDraft();
      clearDocumentImport();
    }
    const select = $("caseSelect");
    const deletedOption = [...select.options].find((option) => option.value === String(caseId));
    if (deletedOption) select.removeChild(deletedOption);
    if (deletedIsSelected) {
      select.value = "";
      resetSelectedCaseContext();
    }
    setWorkspaceNotice(`已删除个案${payload.deleted_case.title}。`, "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "个案删除没有完成，请稍后重试。"), "error");
  } finally {
    if (isAccountContextCurrent(accountContext)) {
      updateCaseActions();
    }
  }
}

async function exportWorkspaceBackup() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  $("exportWorkspaceButton").disabled = true;
  setWorkspaceNotice("正在生成工作台备份…", "running");
  try {
    const payload = await postJson("/api/workspace", { action: "export" });
    if (!isCurrent()) return;
    renderWorkspaceBackupSummary(payload);
    setWorkspaceNotice("工作台备份已生成。", "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "工作台备份没有生成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      $("exportWorkspaceButton").disabled = false;
    }
  }
}

async function refreshWorkspaceGovernance() {
  invalidateGovernanceLoad();
  const sequence = state.governanceLoadSequence;
  const accountContext = captureAccountContext();
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.governanceLoadController = controller;
  const isCurrent = () => (
    sequence === state.governanceLoadSequence
    && isAccountContextCurrent(accountContext)
  );
  try {
    const payload = await postJson(
      "/api/workspace",
      { action: "status" },
      { signal: controller && controller.signal },
    );
    if (!isCurrent()) {
      return;
    }
    renderWorkspaceGovernance(payload);
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) {
      return;
    }
    setWorkspaceNotice(safeErrorMessage(error, "数据状态暂时无法加载，请稍后重试。"), "error");
  } finally {
    if (sequence === state.governanceLoadSequence) {
      state.governanceLoadController = null;
    }
  }
}

async function pruneWorkspaceRetention() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  const retentionDays = state.workspacePolicy && state.workspacePolicy.retention_days;
  if (!retentionDays) {
    setWorkspaceNotice("当前部署没有配置数据保留期限。", "error");
    return;
  }
  if (!window.confirm(`Prune uploads, saved runs, and audit activity older than ${retentionDays} days?`)) {
    return;
  }
  $("pruneWorkspaceButton").disabled = true;
  setWorkspaceNotice("正在清理过期数据…", "running");
  try {
    const payload = await postJson("/api/workspace", { action: "prune" });
    if (!isCurrent()) return;
    renderWorkspaceGovernance(payload);
    await loadCases();
    if (!isCurrent()) return;
    setWorkspaceNotice("过期数据已清理。", "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "过期数据清理没有完成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      $("pruneWorkspaceButton").disabled = false;
    }
  }
}

async function resetWorkspace() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  if (!window.confirm("Delete all cases, uploads, saved runs, and workspace activity for this account?")) {
    return;
  }
  const confirmText = window.prompt('Type "DELETE WORKSPACE" to continue.');
  if (confirmText !== "DELETE WORKSPACE") {
    setWorkspaceNotice("已取消清空工作台。", "idle");
    return;
  }
  $("resetWorkspaceButton").disabled = true;
  setWorkspaceNotice("正在清空工作台数据…", "running");
  try {
    const payload = await postJson("/api/workspace", {
      action: "reset",
      confirm_text: confirmText,
    });
    if (!isCurrent()) return;
    clearOcrDraft();
    clearDocumentImport();
    clearOcrComposerDrafts();
    state.deletedCaseIds.clear();
    $("inputText").value = "";
    renderWorkspaceBackupSummary(null);
    renderWorkspaceGovernance({ policy: payload.policy, summary: { counts: {}, storage: { total_bytes: 0 } } });
    await loadCases();
    if (!isCurrent()) return;
    setWorkspaceNotice("工作台已清空。", "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "工作台清空没有完成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      $("resetWorkspaceButton").disabled = false;
    }
  }
}

async function restoreWorkspaceBackup() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  const file = $("workspaceBackupUpload").files[0];
  if (!file) {
    setWorkspaceNotice("请先选择工作台备份 .zip 文件。", "error");
    return;
  }
  if (!window.confirm("Restoring a backup will replace this account's current cases, uploads, and run history. Continue?")) {
    return;
  }
  $("restoreWorkspaceButton").disabled = true;
  setWorkspaceNotice("正在恢复工作台备份…", "running");
  try {
    const backupBase64 = await fileToBase64(file);
    if (!isCurrent()) return;
    const payload = await postJson("/api/workspace", {
      action: "restore",
      backup_base64: backupBase64,
    });
    if (!isCurrent()) return;
    clearOcrDraft();
    clearDocumentImport();
    clearOcrComposerDrafts();
    state.deletedCaseIds.clear();
    $("inputText").value = "";
    renderWorkspaceBackupSummary(null);
    $("workspaceBackupUpload").value = "";
    await loadCases();
    if (!isCurrent()) return;
    setWorkspaceNotice("工作台备份已恢复。", "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "工作台备份恢复没有完成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      $("restoreWorkspaceButton").disabled = false;
    }
  }
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      resolve(result.includes(",") ? result.split(",", 2)[1] : result);
    };
    reader.onerror = () => reject(reader.error);
    reader.readAsDataURL(file);
  });
}

function ocrContextIsCurrent(context, caseId, sequence) {
  return sequence === state.ocrRequestSequence
    && isAccountContextCurrent(context)
    && context.caseGeneration === state.caseGeneration
    && String(selectedCaseId()) === String(caseId)
    && String(state.caseId) === String(caseId);
}

function showOcrReview({ imageUrl, text, originalBytes = null, compressedBytes = null, readOnly = false }) {
  const image = $("ocrPreviewImage");
  const link = $("ocrOpenImageLink");
  if (!$("ocrZoomButton")) {
    const zoom = document.createElement("button");
    zoom.id = "ocrZoomButton";
    zoom.className = "ghost-button mini-button";
    zoom.type = "button";
    zoom.textContent = "放大图片";
    zoom.setAttribute("aria-pressed", "false");
    zoom.addEventListener("click", toggleOcrImageZoom);
    link.insertAdjacentElement("beforebegin", zoom);
  }
  image.src = imageUrl;
  link.href = imageUrl;
  link.classList.remove("zoomed");
  const transcript = $("ocrTranscript");
  transcript.value = text;
  transcript.readOnly = readOnly;
  const transcriptLabel = transcript.closest("label")?.querySelector("strong");
  if (transcriptLabel) transcriptLabel.textContent = readOnly ? "已保存转写（只读）" : "可编辑转写";
  $("ocrConfirmButton").hidden = readOnly;
  $("ocrConfirmButton").disabled = false;
  $("ocrAppendButton").hidden = !readOnly;
  $("ocrAppendButton").disabled = false;
  $("ocrCancelButton").textContent = readOnly ? "关闭" : "取消";
  const size = $("ocrSizeInfo");
  size.textContent = originalBytes === null
    ? `已保存图片：${formatBytes(compressedBytes)}`
    : `原图：${formatBytes(originalBytes)}｜压缩版：${formatBytes(compressedBytes)}`;
  $("ocrReviewPanel").hidden = false;
}

function toggleOcrImageZoom() {
  const link = $("ocrOpenImageLink");
  const zoomed = link.classList.toggle("zoomed");
  const button = $("ocrZoomButton");
  button.textContent = zoomed ? "缩小图片" : "放大图片";
  button.setAttribute("aria-pressed", zoomed ? "true" : "false");
}

function appendOcrText(text) {
  const caseId = String(selectedCaseId());
  if (!caseId || !state.user || !String(text || "").trim()) return false;
  const input = $("inputText");
  if (state.continuationController) state.continuationController.clear();
  input.value = input.value ? `${input.value}\n\n${text}` : text;
  state.ocrComposerCaseId = caseId;
  state.ocrComposerDrafts.set(caseId, input.value);
  const undo = $("undoContinuationButton");
  if (undo) undo.hidden = true;
  return true;
}

async function previewOcrImage() {
  if (documentImportController && !documentImportController.canReplace()) return;
  const file = $("ocrImageInput").files && $("ocrImageInput").files[0];
  clearDocumentImport();
  clearOcrDraft();
  if (!file) return;
  const caseId = String(selectedCaseId());
  if (!state.user || !caseId) {
    setOcrStatus("请先登录并选择或创建个案，再导入笔记图片。", "error");
    return;
  }
  if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 4 * 1024 * 1024 || file.size <= 0) {
    setOcrStatus("请选择不超过 4 MiB 的单张 JPG、PNG 或 WebP 图片。", "error");
    return;
  }
  const context = captureAccountContext();
  const sequence = state.ocrRequestSequence;
  const isCurrent = () => ocrContextIsCurrent(context, caseId, sequence);
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.ocrRequestController = controller;
  $("ocrStopButton").hidden = false;
  setOcrStatus("正在压缩并识别图片，请稍候；可随时取消。", "running");
  try {
    const contentBase64 = await fileToBase64(file);
    if (!isCurrent()) return;
    const response = await postJson("/api/ocr/preview", {
      case_id: Number(caseId),
      filename: file.name,
      content_base64: contentBase64,
    }, { signal: controller && controller.signal });
    if (!isCurrent()) return;
    const draft = response.draft;
    if (response.status !== "success" || !draft || draft.content_type !== "image/webp" || !draft.receipt || !draft.image_base64) {
      throw new Error("Invalid OCR preview response.");
    }
    state.ocrDraft = draft;
    showOcrReview({
      imageUrl: `data:image/webp;base64,${draft.image_base64}`,
      text: String(draft.text || ""),
      originalBytes: draft.original_size_bytes,
      compressedBytes: draft.size_bytes,
    });
    setOcrStatus("识别草稿尚未保存。请对照图片修订，再明确确认。", "success");
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) return;
    state.ocrDraft = null;
    setOcrStatus(safeErrorMessage(error, "图片识别失败，请检查格式后重试。"), "error");
  } finally {
    if (isCurrent()) {
      state.ocrRequestController = null;
      $("ocrStopButton").hidden = true;
    }
  }
}

async function confirmOcrDraft() {
  const draft = state.ocrDraft;
  const button = $("ocrConfirmButton");
  if (!draft || button.disabled) return;
  const transcript = $("ocrTranscript");
  const text = transcript.value;
  if (!text.trim() || text.length > 50000) {
    setOcrStatus("请填写并复核转写内容（最多 50000 字）。", "error");
    return;
  }
  const caseId = String(selectedCaseId());
  const context = captureAccountContext();
  invalidateOcrRequest();
  const sequence = state.ocrRequestSequence;
  const isCurrent = () => ocrContextIsCurrent(context, caseId, sequence);
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.ocrRequestController = controller;
  button.disabled = true;
  transcript.readOnly = true;
  setOcrStatus("正在保存图片和已修订转写…", "running");
  try {
    const response = await postJson("/api/ocr/confirm", {
      case_id: Number(caseId),
      receipt: draft.receipt,
      image_base64: draft.image_base64,
      text,
      confirm: true,
    }, { signal: controller && controller.signal });
    if (!isCurrent()) return;
    const upload = response.upload;
    if (response.status !== "success" || !upload || upload.purpose !== "ocr_source" || String(upload.case_id) !== caseId || typeof upload.confirmed_text !== "string") {
      throw new Error("Invalid OCR confirmation response.");
    }
    appendOcrText(upload.confirmed_text);
    clearOcrDraft();
    setOcrStatus("图片与转写已保存，并已加入输入区；生成结果仍需手动点击。", "success");
    await loadCaseDetail(caseId);
  } catch (error) {
    if (!isCurrent() || isAbortError(error)) return;
    transcript.readOnly = false;
    if (error.code === "receipt_invalid") {
      state.ocrDraft = null;
      button.disabled = true;
      setOcrStatus("图片预览已失效，请重新导入并识别。", "error");
    } else {
      setOcrStatus(safeErrorMessage(error, "保存失败；图片和修订内容仍在，可重试。"), "error");
      button.disabled = false;
    }
  } finally {
    if (isCurrent()) state.ocrRequestController = null;
  }
}

async function openOcrMaterial(uploadId) {
  if (documentImportController && !documentImportController.canReplace()) return;
  clearDocumentImport();
  clearOcrDraft();
  const caseId = String(selectedCaseId());
  if (!state.user || !caseId) {
    setOcrStatus("请先选择个案。", "error");
    return null;
  }
  const context = captureAccountContext();
  const sequence = state.ocrRequestSequence;
  const isCurrent = () => ocrContextIsCurrent(context, caseId, sequence);
  const controller = typeof AbortController === "function" ? new AbortController() : null;
  state.ocrRequestController = controller;
  setOcrStatus("正在打开已保存的图片与转写…", "running");
  try {
    const response = await getJson(`/api/ocr/materials/${encodeURIComponent(uploadId)}`, { signal: controller && controller.signal });
    if (!isCurrent()) return null;
    const upload = response.upload;
    if (response.status !== "success" || !upload || upload.purpose !== "ocr_source" || String(upload.case_id) !== caseId || !String(upload.download_url || "").startsWith("/") || String(upload.download_url).startsWith("//")) {
      throw new Error("Invalid OCR material response.");
    }
    state.ocrOpenedText = String(upload.confirmed_text || "");
    state.ocrOpenedAppended = false;
    showOcrReview({ imageUrl: upload.download_url, text: state.ocrOpenedText, compressedBytes: upload.size_bytes, readOnly: true });
    setOcrStatus("已保存材料只读展示；追加到输入区不会自动生成结果。", "success");
    return upload;
  } catch (error) {
    if (isCurrent() && !isAbortError(error)) setOcrStatus(safeErrorMessage(error, "无法打开这份图片材料。"), "error");
    return null;
  } finally {
    if (isCurrent()) state.ocrRequestController = null;
  }
}

function appendOpenedOcrMaterial() {
  if (!state.ocrOpenedText || state.ocrOpenedAppended) return;
  if (appendOcrText(state.ocrOpenedText)) {
    state.ocrOpenedAppended = true;
    $("ocrAppendButton").disabled = true;
    setOcrStatus("已加入输入区；生成结果仍需手动点击。", "success");
  }
}

async function appendSavedOcrMaterial(uploadId) {
  if (await openOcrMaterial(uploadId)) appendOpenedOcrMaterial();
}

async function uploadTemplate() {
  const accountContext = captureAccountContext();
  const operationCaseId = selectedCaseId();
  const isCurrent = () => isAccountContextCurrent(accountContext) && accountContext.caseGeneration === state.caseGeneration && selectedCaseId() === operationCaseId;
  const file = $("templateUpload").files[0];
  if (!file) {
    return;
  }
  setTemplateStatus("正在上传模板…", "上传模板");
  try {
    const contentBase64 = await fileToBase64(file);
    if (!isCurrent()) return;
    const data = await postJson("/api/upload", {
      filename: file.name,
      content_type: file.type,
      content_base64: contentBase64,
      case_id: selectedCaseId(),
    });
    if (!isCurrent()) return;
    setSelectedTemplate(
      data.upload.template_ref || "",
      data.upload.original_name || file.name,
      "Template uploaded. You can scan slots or start intelligent drafting now.",
    );
    state.workspacePolicy = data.policy || state.workspacePolicy;
    if (selectedCaseId()) {
      await loadCaseDetail(selectedCaseId());
      if (!isCurrent()) return;
    }
    await refreshWorkspaceGovernance();
    if (!isCurrent()) return;
  } catch (error) {
    if (!isCurrent()) return;
    setTemplateStatus(safeErrorMessage(error, "模板上传没有完成，请稍后重试。"), "模板上传失败");
  }
}

async function changeWorkspacePassword() {
  const accountContext = captureAccountContext();
  const isCurrent = () => isAccountContextCurrent(accountContext);
  if (!state.user) {
    setWorkspaceNotice(t("password.loginFirst"), "error");
    return;
  }
  const currentPassword = $("accountCurrentPassword").value;
  const newPassword = $("accountNewPassword").value;
  const newPasswordConfirm = $("accountNewPasswordConfirm").value;
  if (!currentPassword || !newPassword || !newPasswordConfirm) {
    setWorkspaceNotice(t("password.fillFields"), "error");
    return;
  }
  const button = $("changePasswordButton");
  button.disabled = true;
  try {
    const data = await postJson("/api/account", {
      action: "change_password",
      current_password: currentPassword,
      new_password: newPassword,
      new_password_confirm: newPasswordConfirm,
    });
    if (!isCurrent()) return;
    state.user = data.user || state.user;
    renderAccountSummary(state.user);
    $("accountCurrentPassword").value = "";
    $("accountNewPassword").value = "";
    $("accountNewPasswordConfirm").value = "";
    setWorkspaceNotice(data.message || t("password.updated"), "success");
  } catch (error) {
    if (!isCurrent()) return;
    setWorkspaceNotice(safeErrorMessage(error, "密码修改没有完成，请稍后重试。"), "error");
  } finally {
    if (isCurrent()) {
      button.disabled = false;
    }
  }
}

function initializeWorkspaceBackupUi() {
  const exportButton = $("exportWorkspaceButton");
  const restoreButton = $("restoreWorkspaceButton");
  if (exportButton) {
    exportButton.textContent = t("workspace.export");
  }
  if (restoreButton) {
    restoreButton.textContent = t("workspace.restore");
  }
  const refreshButton = $("refreshWorkspaceGovernanceButton");
  if (refreshButton) {
    refreshButton.textContent = t("workspace.refresh");
  }
  const pruneButton = $("pruneWorkspaceButton");
  if (pruneButton) {
    pruneButton.textContent = t("workspace.prune");
  }
  const resetButton = $("resetWorkspaceButton");
  if (resetButton) {
    resetButton.textContent = t("workspace.clear");
  }
  const uploadInput = $("workspaceBackupUpload");
  if (uploadInput) {
    const fieldLabel = uploadInput.closest(".field");
    if (fieldLabel) {
      const span = fieldLabel.querySelector("span");
      if (span) {
        span.textContent = t("workspace.backupLabel");
      }
    }
  }
}

function initializeContinuationUi() {
  const input = $("inputText");
  const ghost = $("completionGhost");
  const status = $("completionStatus");
  const enabled = $("completionEnabled");
  const undoButton = $("undoContinuationButton");
  const factory = typeof window !== "undefined" && window.WorkbenchCompletion
    ? window.WorkbenchCompletion.createContinuationController
    : null;
  const request = typeof window !== "undefined" && typeof window.WorkbenchContinuationRequest === "function"
    ? window.WorkbenchContinuationRequest
    : requestContinuation;
  if (!input || !factory) {
    if (status) status.textContent = "续写服务尚未接通";
    return;
  }
  state.continuationController = factory({
    input,
    ghost,
    status,
    enabled,
    request,
    delay: 650,
    onChange: (event) => {
      if (!undoButton) {
        return;
      }
      if (event.type === "continuation-accepted") {
        undoButton.hidden = false;
      } else if (event.type === "continuation-undone" || event.type === "input") {
        undoButton.hidden = true;
      }
    },
  });
  if (undoButton) {
    undoButton.addEventListener("click", () => {
      if (state.continuationController && state.continuationController.undo()) {
        undoButton.hidden = true;
      }
    });
  }
}

// Browser bootstrap
const imageImportArea = document.querySelector(".ocr-import");
const documentImportArea = document.querySelector(".document-import");
if (imageImportArea && documentImportArea) imageImportArea.insertAdjacentElement("afterend", documentImportArea);
document.querySelectorAll(".accordion-trigger").forEach((button) => {
  button.addEventListener("click", () => {
    const section = button.closest(".accordion-section");
    const nextActive = !section.classList.contains("active");
    document.querySelectorAll(".accordion-section").forEach((item) => {
      item.classList.remove("active");
      item.querySelector(".accordion-trigger").setAttribute("aria-expanded", "false");
    });
    if (nextActive) {
      section.classList.add("active");
      button.setAttribute("aria-expanded", "true");
    }
  });
});

document.addEventListener("pointermove", (event) => {
  document.documentElement.style.setProperty("--mouse-x", `${event.clientX}px`);
  document.documentElement.style.setProperty("--mouse-y", `${event.clientY}px`);
});

$("runButton").addEventListener("click", () => runAgent());
$("retryRunButton").addEventListener("click", retryRun);
$("documentOpenButton").addEventListener("click", () => {
  state.documentPanelClosed = false;
  setDocumentPanelVisibility(Boolean(state.documentArtifactKey));
});
$("documentPanelCloseButton").addEventListener("click", () => {
  state.documentPanelClosed = true;
  setDocumentPanelVisibility(false);
});
$("documentReloadButton").addEventListener("click", reloadCurrentDocument);
$("documentSaveButton").addEventListener("click", () => {
  if (state.documentEditor) {
    state.documentEditor.save();
  }
});
$("documentRegenerateButton").addEventListener("click", () => {
  if (state.documentEditor) {
    state.documentEditor.regenerate();
  }
});
$("sideCollapseButton").addEventListener("click", () => setSideCollapsed(true));
$("sideExpandButton").addEventListener("click", () => setSideCollapsed(false));
$("sideResizeHandle").addEventListener("pointerdown", beginSideResize);
$("startLoginButton").addEventListener("click", completeIntro);
$("skipIntroButton").addEventListener("click", completeIntro);
$("replayIntroButton").addEventListener("click", (event) => {
  event.preventDefault();
  showIntro();
});
$("localeZhButton").addEventListener("click", () => applyLocale("zh-CN"));
$("localeEnButton").addEventListener("click", () => applyLocale("en"));
$("workspaceLocaleZhButton").addEventListener("click", () => applyLocale("zh-CN"));
$("workspaceLocaleEnButton").addEventListener("click", () => applyLocale("en"));
$("authModeLogin").addEventListener("click", () => setAuthMode("login"));
$("authModeSignup").addEventListener("click", () => setAuthMode("signup"));
$("loginForm").addEventListener("submit", submitAuthForm);
$("logoutButton").addEventListener("click", logout);
$("createCaseButton").addEventListener("click", createCase);
$("saveCaseButton").addEventListener("click", saveCaseNotes);
$("exportCaseButton").addEventListener("click", exportCasePackage);
ensureDeleteCaseButton().addEventListener("click", deleteCase);
$("exportWorkspaceButton").addEventListener("click", exportWorkspaceBackup);
$("restoreWorkspaceButton").addEventListener("click", restoreWorkspaceBackup);
$("refreshWorkspaceGovernanceButton").addEventListener("click", refreshWorkspaceGovernance);
$("pruneWorkspaceButton").addEventListener("click", pruneWorkspaceRetention);
$("resetWorkspaceButton").addEventListener("click", resetWorkspace);
$("changePasswordButton").addEventListener("click", changeWorkspacePassword);
$("caseSelect").addEventListener("change", changeSelectedCase);
$("ocrImageInput").addEventListener("change", previewOcrImage);
documentImportController = createDocumentImportController();
if (documentImportController) documentImportController.bind();
$("ocrStopButton").addEventListener("click", () => {
  clearOcrDraft();
  setOcrStatus("已取消识别；未保存图片或转写。", "idle");
});
$("ocrConfirmButton").addEventListener("click", confirmOcrDraft);
$("ocrCancelButton").addEventListener("click", () => clearOcrDraft());
$("ocrAppendButton").addEventListener("click", appendOpenedOcrMaterial);
$("templatePath").addEventListener("input", syncTemplateSelectionFromInput);
$("templateUpload").addEventListener("change", uploadTemplate);
$("inspectTemplateButton").addEventListener("click", inspectTemplate);
$("draftTemplateButton").addEventListener("click", draftTemplate);
$("fillTemplateButton").addEventListener("click", fillTemplateFromStructured);

applyLocale(localStorage.getItem(LOCALE_KEY) || DEFAULT_LOCALE);
primeLoginForm();
initializeWorkspaceBackupUi();
updateCaseActions();
applySavedSidePanelState();
updateTemplateAvailability();
clearCaseDetail();
clearDemoCatalog();
renderAccountSummary(null);
renderWorkspaceGovernance(null);
renderConversation();
initializeContinuationUi();
checkSession();
