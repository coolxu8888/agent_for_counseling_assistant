(function (root) {
  "use strict";

  const scenarios = {
    "case-family-boundary": {
      title: "推荐示例：家庭压力与个案背景",
      summary: "整理家庭压力、工作焦虑、保护因素与待了解的信息，适合首次体验个案背景整理。",
      input: "请按生物、心理、社会三个方面整理这份去标识化的个案背景。来访者为 24 岁女性，刚入职，近半年因家人催婚和工作绩效焦虑而失眠。上周与父亲争执后，她独自大量饮酒，但否认自伤想法。她已完成两次外部咨询，目前困扰包括情绪波动、注意力下降，以及回避与家人沟通。请分别整理主要困扰、已知事实、工作假设、待补充信息、保护因素和风险追问。",
    },
    "intake_sleep-stress": {
      title: "首访提纲：睡眠与升学压力",
      summary: "根据去标识化的睡眠、升学压力与室友冲突材料，准备首访问题及风险和保护因素追问。",
      input: "请为一位去标识化的大学女生准备初访信息收集提纲。近两周，升学压力使她睡眠变差，与室友的冲突也增加了压力。她偶尔表示“想消失一会儿”，但报告没有计划，仍愿意继续上课。请准备首次会谈的问题，并清楚标出需要追问的风险因素和保护因素。",
    },
    "initial-interview-material-to-bps-background": {
      title: "个案背景：整理已完成的首访记录",
      summary: "将已完成的首访记录按 BPS 整理为督导讨论用的个案背景，保留事实、假设、保护因素和风险追问。",
      input: "以下是已完成的首次访谈记录。请按 BPS 整理为督导讨论用的个案背景，清楚区分已知事实、工作假设、保护因素和风险追问，不沿用固定的初访总结模板。",
    },
    "chinese-intake-material-to-bps-background": {
      title: "个案背景：梳理首访材料中的信息缺口",
      summary: "按 BPS 梳理首访材料中的已知事实、信息缺口、保护因素和风险追问，供督导讨论。",
      input: "把这份首访材料改写成督导讨论用的个案背景，按 BPS 整理已知事实、信息缺口、保护因素和风险追问，而不是固定初访总结模板。",
    },
    "loose-intake-summary-negation-to-bps-background": {
      title: "个案背景：从首访记录转为督导材料",
      summary: "将首访记录转为 BPS 个案背景，整理已知事实、保护因素和风险追问。",
      input: "请将这些已完成的首访记录按 BPS 整理为督导讨论用的个案背景，包含已知事实、保护因素和风险追问，不沿用常规初访总结的格式。",
    },
    "chinese-loose-intake-summary-negation-to-bps-background": {
      title: "个案背景：按督导讨论需要重新整理",
      summary: "把已完成的首访材料整理为督导讨论用的 BPS 个案背景，标明信息缺口、保护因素和风险追问。",
      input: "请把这份已完成的首访材料整理成督导讨论用的个案背景，按 BPS 梳理已知事实、信息缺口、保护因素和风险追问，不要还是按常规初访总结。",
    },
    "regular-intake-summary-negation-to-bps-background": {
      title: "个案背景：保密边界与风险追问",
      summary: "将首访材料整理为督导讨论用的 BPS 个案背景，保留保密边界、风险追问和保护因素。",
      input: "请将这些已完成的首访材料按 BPS 整理为督导讨论用的个案背景，保留保密边界、风险追问和保护因素。这份材料用于个案讨论，不要沿用常规初访总结的格式。",
    },
    "standard-risk-block-negation-to-bps-background": {
      title: "个案背景：整合风险与保护因素",
      summary: "将首次访谈材料整理为督导个案背景，把风险追问和保护因素纳入整体背景。",
      input: "请用已完成的首次访谈材料撰写督导讨论用的个案背景，包含保护因素和风险追问，不要套用标准初访总结中的风险栏目。",
    },
    "bilingual-risk-block-negation-to-bps-background": {
      title: "个案背景：保留保护因素与后续追问",
      summary: "整理首次访谈材料中的保护因素和风险追问，形成督导讨论用的个案背景。",
      input: "请把已完成的首次会谈材料整理成督导讨论用的个案背景，保留保护因素和风险追问，不要把它放回标准初访总结的风险栏目。",
    },
    "session-sleep-communication": {
      title: "咨询记录：睡眠与家庭沟通",
      summary: "根据去标识化的会谈材料，记录主要议题、情绪识别工作、风险信息和后续待补充内容。",
      input: "请根据以下去标识化材料撰写咨询记录。来访者报告最近一周入睡困难，与母亲交谈后感到委屈。她否认自伤或自杀计划。本次会谈聚焦情绪识别，以及为下一次困难的沟通做准备。请生成咨询记录，并保留仍需后续了解的细节。",
    },
    "session-dap-risk-change": {
      title: "DAP 咨询记录：风险变化与跟进",
      summary: "按 DAP 整理去标识化的会谈材料，清楚记录风险变化及咨询师的跟进行动。",
      input: "请根据以下去标识化会谈笔记撰写 DAP 咨询记录。来访者说惊恐程度较上周下降，但仍担心明天的工作汇报会出错。她否认当前有自杀计划或意图，但上周曾说有时希望自己能消失。今天，咨询师回顾了风险变化，确认她今晚会联系一位朋友，并请她在自杀想法加重时回来咨询。请清楚记录风险变化，结论以本次材料提供的信息为限。",
    },
    "session-birp-risk-change": {
      title: "BIRP 咨询记录：情绪变化与支持安排",
      summary: "按 BIRP 整理会谈笔记，保留保密边界、风险变化及咨询师的后续工作。",
      input: "请根据今天的去标识化会谈笔记撰写 BIRP 咨询记录。来访者描述与室友冲突后哭泣，连续三晚睡眠变差，并说“有时只想消失一会儿”，但否认当前有自杀计划或意图。咨询师回顾了保密边界，示范了回到当下的稳定练习，并确认如果今晚情绪明显升级，她会联系一位朋友。请保持 BIRP 结构清晰，根据已提供的信息记录风险变化，只保留面向咨询师的后续行动。",
    },
    "conceptualization-criticism-cycle": {
      title: "CBT 个案概念化：批评、焦虑与回避",
      summary: "基于去标识化材料形成 CBT 工作假设，区分事实、风险信息和待核实问题，聚焦概念化。",
      input: "请为以下去标识化个案整理 CBT 个案概念化。来访者为 26 岁女性教师，在绩效评估前会强烈焦虑，连续数日反复回想受到的批评，随后回避回复同事。她成长过程中经常被拿来与表现更好的堂表亲比较。最近与主管发生冲突后，她报告睡眠不佳，并出现“只要犯一个错误，大家就会发现我不够好”等想法。她否认有自杀计划。请区分已知事实、工作假设、风险考量和仍需核实的问题。",
    },
    "conceptualization-bilingual-session-note-boundary": {
      title: "CBT 个案概念化：以会谈记录为素材",
      summary: "以今天的会谈记录为素材形成 CBT 个案概念化，区分事实、工作假设、风险信息和待核实问题。",
      input: "请根据今天的会谈记录整理 CBT 个案概念化，保留工作假设，不要写成咨询记录。请区分已知事实、工作假设、风险考量和仍需核实的问题。",
    },
    "next-session-criticism-cycle": {
      title: "下次会谈计划：应对批评与回避",
      summary: "围绕去标识化个案的批评、焦虑与回避循环，拟定一次 CBT 会谈的目标、问题和风险检查点。",
      input: "请为以下去标识化个案制定 CBT 下次会谈计划。来访者为 26 岁女性教师，在绩效评估前会强烈焦虑，连续数日反复回想受到的批评，并在冲突后回避回复同事。上次会谈梳理出可能存在的“批评—焦虑—回避”循环，她否认有自杀计划。请只为下一次咨询拟定计划，包含会谈目标、工作重点、建议提问、风险检查点，以及由咨询师判断是否采用的可选会谈间任务。",
    },
    "next-session-chinese-session-note-source-material": {
      title: "下次会谈计划：从本次记录安排后续工作",
      summary: "以今天的会谈记录为素材，聚焦下一次会谈并保留风险检查点。",
      input: "请用今天的会谈记录作为素材，整理下一次咨询计划，保留风险检查点，不要写成咨询记录，只聚焦下一次会谈。",
    },
    "roadmap-criticism-cycle": {
      title: "多次会谈路线图：分阶段处理焦虑与回避",
      summary: "为去标识化个案安排整合取向的分阶段咨询路线图，包含假设核实、风险监测及协作或转介提醒。",
      input: "请为以下去标识化个案制定整合取向的咨询路线图。来访者为 26 岁女性教师，在绩效评估前会强烈焦虑，连续数日反复回想受到的批评，并在冲突后回避回复同事。前期工作发现可能存在“批评—焦虑—回避”循环，与主管冲突后睡眠不佳；来访者未报告自杀计划。请在现有材料范围内拟定路线图，包含阶段安排、待验证的假设、各次会谈重点的可选方向、风险监测检查点、协作或转介提醒，并明确不应开展的工作。",
    },
    "roadmap-bilingual-session-note-source-material": {
      title: "多次会谈路线图：从下次会谈到后续阶段",
      summary: "以今天的会谈记录为素材，安排下一次及后续阶段的咨询工作，保留风险检查点。",
      input: "请把今天的会谈记录作为素材，整理接下来几次咨询的路线图，包含紧接着的下一次会谈和后续阶段，保留风险检查点，不要写成咨询记录。",
    },
  };

  const templates = {
    "4.心理咨询初始访谈表_20210906": {
      title: "心理咨询初始访谈表",
      summary: "内置 Word 模板，用于整理心理咨询首次访谈材料。",
    },
    "w2-bps-case-background-template": {
      title: "BPS 个案背景模板",
      summary: "内置 Word 模板，用于整理生物、心理、社会方面的个案背景。",
    },
    "w3-soap-session-note-template": {
      title: "咨询记录模板",
      summary: "内置 Word 模板，按主观资料、客观资料、评估与计划整理咨询记录。",
    },
    "w4-case-conceptualization-template": {
      title: "个案概念化模板",
      summary: "内置 Word 模板，用于整理个案概念化。",
    },
    "w5-next-session-plan-template": {
      title: "下次会谈计划模板",
      summary: "内置 Word 模板，用于安排下一次咨询的目标与工作重点。",
    },
    "w6-counseling-roadmap-template": {
      title: "多次会谈路线图模板",
      summary: "内置 Word 模板，用于分阶段安排后续咨询工作。",
    },
  };

  function isChinese(locale) {
    return /^zh(?:-|$)/i.test(String(locale || ""));
  }

  function localizeScenario(scenario, locale) {
    if (!scenario || !isChinese(locale) || !Object.hasOwn(scenarios, scenario.id)) return scenario;
    const translated = scenarios[scenario.id];
    // Preserve the facts in already-Chinese material, which can be more specific than the server sample.
    const source = String(scenario.input || "");
    const words = source.match(/[A-Za-z]+/g) || [];
    const alreadyChinese = /[\u3400-\u9fff]/.test(source)
      && words.every((word) => ["BPS", "CBT", "DAP", "BIRP"].includes(word));
    let input = alreadyChinese ? source : translated.input;
    if (scenario.id === "intake_sleep-stress") {
      // This sample requests preparation; the router reserves "首访" for completed intake notes.
      input = input.replaceAll("首访", "初访");
    }
    if (scenario.id === "next-session-criticism-cycle"
      && source.includes("clarified a criticism-anxiety-avoidance cycle")) {
      input = input.replace("梳理出可能存在的", "梳理出");
    }
    return { ...scenario, ...translated, input };
  }

  function localizeTemplate(template, locale) {
    if (!template || !isChinese(locale)) return template;
    const reference = String(template.template_ref || "");
    if (reference && !reference.startsWith("demo:")) return template;
    const key = reference.startsWith("demo:") ? reference.slice(5) : template.id || template.title;
    if (!Object.hasOwn(templates, key)) return template;
    return { ...template, ...templates[key] };
  }

  root.WorkbenchDemoLocale = Object.freeze({ localizeScenario, localizeTemplate });
})(typeof window !== "undefined" ? window : globalThis);
