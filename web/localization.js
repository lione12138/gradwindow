const COUNTRY_ZH = {
  Argentina: "阿根廷",
  Australia: "澳大利亚",
  Austria: "奥地利",
  Belgium: "比利时",
  Brazil: "巴西",
  Canada: "加拿大",
  Chile: "智利",
  "China (Mainland)": "中国大陆",
  Denmark: "丹麦",
  Estonia: "爱沙尼亚",
  Finland: "芬兰",
  France: "法国",
  Germany: "德国",
  "Hong Kong SAR": "中国香港",
  "Hong Kong SAR, China": "中国香港",
  India: "印度",
  Indonesia: "印度尼西亚",
  Ireland: "爱尔兰",
  Italy: "意大利",
  Japan: "日本",
  Kazakhstan: "哈萨克斯坦",
  Latvia: "拉脱维亚",
  Macao: "中国澳门",
  Malaysia: "马来西亚",
  Mexico: "墨西哥",
  Netherlands: "荷兰",
  "New Zealand": "新西兰",
  Norway: "挪威",
  Qatar: "卡塔尔",
  "Republic of Korea": "韩国",
  Russia: "俄罗斯",
  "Russian Federation": "俄罗斯",
  "Saudi Arabia": "沙特阿拉伯",
  Singapore: "新加坡",
  "South Africa": "南非",
  "South Korea": "韩国",
  Spain: "西班牙",
  Sweden: "瑞典",
  Switzerland: "瑞士",
  Taiwan: "中国台湾",
  "United Arab Emirates": "阿联酋",
  "United Kingdom": "英国",
  "United States": "美国",
  "United States of America": "美国",
};

const REGION_ZH = {
  Africa: "非洲",
  Americas: "美洲",
  Asia: "亚洲",
  Europe: "欧洲",
  Oceania: "大洋洲",
};

const PROGRAMME_ZH = {
  "brown-computer-science-scm": "计算机科学理学硕士",
  "cambridge-advanced-chemical-engineering-mphil": "高级化学工程哲学硕士",
  "cambridge-advanced-computer-science-mphil": "高级计算机科学哲学硕士",
  "cmu-scs-graduate-programmes": "卡内基梅隆大学计算机科学学院研究生项目",
  "cuhk-computer-science-msc": "计算机科学理学硕士",
  "eth-zurich-swiss-federal-institute-of-technology": "学校级硕士申请窗口",
  "fudan-english-taught-international-postgraduate":
    "复旦大学英文授课国际研究生项目",
  "ip-paris-computer-science-masters": "巴黎理工学院计算机科学硕士项目",
  "korea-university-general-graduate-admissions": "高丽大学一般研究生院招生",
  "kyoto-informatics-masters": "京都大学信息学研究科硕士项目",
  "ntu-applied-artificial-intelligence-mcomp": "应用人工智能计算机硕士",
  "ntu-international-degree-admissions": "台湾大学国际学位生招生",
  "penn-engineering-masters": "宾夕法尼亚大学工程学院硕士项目",
  "pku-international-standard-graduate-admissions":
    "北京大学国际研究生常规招生",
  "polyu-information-technology-msc": "信息技术理学硕士",
  "snu-international-graduate-admissions": "首尔大学国际研究生招生",
  "tsinghua-advanced-computing-master": "高级计算硕士项目",
  "ucl-advanced-materials-science-msc": "高级材料科学理学硕士",
  "ucsd-cse-graduate-admissions": "加州大学圣迭戈分校计算机系研究生招生",
  "um-coursework-postgraduate": "马来亚大学授课型研究生项目",
  "utokyo-computer-science-master": "计算机科学硕士项目",
  "yonsei-international-graduate-admissions": "延世大学国际研究生招生",
};

let PROGRAMME_TRANSLATIONS = {};

export function setProgrammeTranslations(payload = {}) {
  const entries = payload.translations || payload.items || {};
  PROGRAMME_TRANSLATIONS = Object.fromEntries(
    Object.entries(entries)
      .map(([scopeId, value]) => {
        const zh =
          typeof value === "string"
            ? value
            : value?.zh || value?.labelZh || value?.titleZh || "";
        const aliasesZh = Array.isArray(value?.aliasesZh)
          ? value.aliasesZh
          : [];
        return [scopeId, { zh, aliasesZh }];
      })
      .filter(([, value]) => value.zh),
  );
}

const ROUND_ZH = {
  "Application period": "申请期",
  "Mon Master application": "Mon Master 平台申请",
  "Programme pre-selection": "项目预选",
  "Programme application": "项目申请",
  "Selection procedure": "选拔程序",
  "Swedish admissions round": "瑞典招生轮次",
  "General application deadline": "一般申请截止日",
  "Regular application deadline": "常规申请截止日",
  "First application round": "第一轮申请",
  "International graduate application": "国际生研究生申请",
  "International online application": "国际生在线申请",
  "IME January application": "IME 1 月申请批次",
  "Taught and mixed-mode programmes": "授课型及混合模式项目",
  "Fall admission": "秋季入学",
  "Summer semester application": "夏季学期申请",
  "Round 4 (Final)": "第四轮（最终轮）",
  "Third priority deadline": "第三优先轮截止日",
  "Fourth priority deadline": "第四优先轮截止日",
  "In-person international deadline": "线下项目国际生截止日",
  "Online final deadline": "在线项目最终截止日",
  "January review deadline": "1 月审理批次截止日",
  "February review deadline": "2 月审理批次截止日",
  "Full-time MBA round 2": "全日制 MBA 第二轮",
  "Full-time MBA round 3": "全日制 MBA 第三轮",
  "Full-time MBA round 4": "全日制 MBA 第四轮",
  "Summer start submission deadline": "夏季入学申请提交截止日",
  "Nanjing University application": "南京大学校内申请",
  "Space-available review deadline": "有余位时的审理截止日",
  Final: "最终轮",
  "Space-available deadline": "有余位时的申请截止日",
  "Rolling deadline": "滚动申请截止日",
  "Domestic application (UNSW Applicant Portal)": "本地生申请（UNSW 申请系统）",
  "Full-time rolling deadline": "全日制滚动申请截止日",
  "Priority 2": "第二优先轮",
  "MoveIN pre-selection only": "仅限 MoveIN 预选申请",
  "Standard deadline": "常规截止日",
  "International Final Deadline": "国际生最终截止日",
  "On-time deadline": "常规申请截止日",
  "Architecture and Design general call": "建筑与设计常规申请",
  "First admission round": "第一轮申请",
  "Guaranteed review deadline": "保证审理截止日",
  "English-taught master’s admissions": "英语授课硕士申请",
  "Late consideration deadline": "补申请审理截止日",
  "Early notification deadline": "提前获知结果的申请截止日",
  "Final submission deadline": "最终提交截止日",
  "Full-time round 2": "全日制第二轮",
  "Domestic Final Deadline": "本地生最终截止日",
  "International application (Onshore)": "国际生申请（澳大利亚境内）",
  "International application (Offshore)": "国际生申请（澳大利亚境外）",
  "Early Action deadline": "提前申请截止日",
  "Master's admissions": "硕士申请",
  "Graduate online admission": "研究生在线申请",
  Regular: "常规轮",
  "Main round": "主轮",
  "Priority round": "优先轮",
  "Final round": "最后一轮",
  "Clearing round": "补录轮",
  "First round": "第一轮",
  "Second round": "第二轮",
  "Third round": "第三轮",
  "Local applicants": "本地申请人",
  "UK applicants": "英国申请人",
  "All applicants": "所有申请人",
  "Non-local applicants": "非本地申请人",
  "ATAS required": "需 ATAS 审查",
  "ATAS exempt": "免 ATAS 审查",
  "February intake application deadline": "2 月入学申请截止",
  "Final application deadline": "最终申请截止日",
  "Start year deadline": "年初入学截止日",
  "Mid-year deadline": "年中入学截止日",
  "Guaranteed consideration": "保证审理截止日",
  "Fall admissions deadline": "秋季入学截止日",
  "Priority Deadline": "优先轮截止日",
  "International Deadline": "国际生截止日",
  "First application deadline": "首次申请截止日",
  "Priority deadline": "优先截止日",
  "Application deadline": "申请截止",
  "Main application deadline": "主要申请截止日",
  "Main deadline": "主要截止日",
  "International students": "国际学生",
  "UK students": "英国学生",
  "UK clinical practitioners only": "仅限符合条件的英国本地在职医护人员",
  "Local Applicants": "本地申请人",
  "Non-local Applicants": "非本地申请人",
  "Round 1 (Main)": "第一轮（主轮）",
  "Full-time Round 1": "全日制第一轮",
  "Full-time Round 2": "全日制第二轮",
  "Full-time": "全日制",
  "Part-time": "兼读制",
  "Full-time Round 2 (Clearing)": "全日制第二轮（补录）",
  "Full-time Non-local Students": "全日制非本地学生",
  "Part-time Round 3": "兼读制第三轮",
  "Round 1 (Early admissions)": "第一轮（提前批）",
  "Round 2 (Main)": "第二轮（主轮）",
  "Round 3 (Clearing)": "第三轮（补录）",
  "Round 3 (Clearing Round)": "第三轮（补录）",
  "Local Students": "本地学生",
  "Non-local Students": "非本地学生",
  "Local students": "本地学生",
  "Non-local students": "非本地学生",
  "Full-Time Program": "全日制项目",
  "Part-Time Program": "非全日制项目",
  "Honors Cooperative Program": "非全日制项目（HCP）",
  "Round 2 (Clearing)": "第二轮（补录）",
  "Overseas applicants": "海外申请人",
  "August entrance examination": "8 月入学考试",
  "Coursework and mixed mode": "授课型及混合模式",
  Coursework: "授课型",
  Clinical: "临床型",
  "Extended deadline": "延期截止",
  "Extended round": "延长轮次",
  "Final deadline": "最终截止",
  "International applications round 1": "国际申请第一轮",
  "International applications round 2": "国际申请第二轮",
  "International Bachelor's window": "境外本科申请窗口",
  "International graduate admissions": "国际研究生招生",
  "International master's application (excluding scholarships)":
    "国际硕士申请（不含奖学金）",
  "International master's application (excluding scholarships) — restricted eligibility":
    "国际硕士申请（限特定申请人，不含奖学金）",
  "International student track": "国际学生通道",
  "IP Paris portal session 1": "巴黎理工学院第一轮",
  "IP Paris portal session 2": "巴黎理工学院第二轮",
  "Main application period": "主要申请期",
  "Non-visa applicants": "无需学生签证申请人",
  "Online application": "在线申请",
  "Phase One": "第一阶段",
  "Phase Two": "第二阶段",
  "Regular admissions": "常规招生",
  "Regular deadline": "常规截止",
  "Standard application": "常规申请",
  "Late deadline": "迟交截止日",
  "Supplemental deadline (space available)": "补录截止日（有余位时）",
  "Rolling deadline (space available)": "滚动申请截止日（有余位时）",
  "Round 1": "第一轮",
  "Round 2": "第二轮",
  "Round 3": "第三轮",
  "Round 4": "第四轮",
  "Round 5": "第五轮",
  "Round 6": "第六轮",
  "Round 7": "第七轮",
  "Round 9": "第九轮",
  "Final round for all applicants": "所有申请人最后一轮",
  "Stage 1": "第一阶段",
  "Stage 2": "第二阶段",
  "Stage 3": "第三阶段",
  "Stage 4": "第四阶段",
  "Stage 5": "第五阶段",
  "Second application round": "第二轮申请",
  "Standard international application period": "国际申请常规批次",
  "Summer entrance examination": "夏季入学考试",
  "Swiss Bachelor's window": "瑞士本科申请窗口",
  "Visa applicants": "需要学生签证申请人",
};

export function countryLabel(country, language = "en") {
  return language === "zh" ? COUNTRY_ZH[country] || country : country;
}

export function regionLabel(region, language = "en") {
  return language === "zh" ? REGION_ZH[region] || region : region;
}

export function schoolLabels(university, language = "en") {
  const english = university.school || "";
  const chinese = university.schoolZh || "";
  return language === "zh"
    ? { primary: chinese || english, secondary: "" }
    : { primary: english, secondary: "" };
}

export function programmeLabel(scopeId, fallback, language = "en") {
  if (language !== "zh") return fallback;
  return (
    PROGRAMME_TRANSLATIONS[scopeId]?.zh || PROGRAMME_ZH[scopeId] || fallback
  );
}

export function programmeSearchText(value) {
  const text = value.normalize("NFKC").trim().toLowerCase();
  // Catalogue subtitles and course headings may use different punctuation.
  // Preserve word order and compact terms such as M&A and C++.
  return (
    text
      .replace(/[():]/g, " ")
      .replace(/\s&(?=\s)/g, " and")
      .replace(/\s+/g, " ")
      .trim() || text
  );
}

export function programmeSearchTerms(scopeId, fallback) {
  const dynamic = PROGRAMME_TRANSLATIONS[scopeId] || {};
  return [
    fallback,
    dynamic.zh,
    ...(dynamic.aliasesZh || []),
    PROGRAMME_ZH[scopeId],
    scopeId,
  ].filter(Boolean);
}

export function roundLabel(round, language = "en") {
  if (!round || language !== "zh") return round || "";
  const ivey = round.match(
    /^Business Analytics \/ Digital Management - Round (\d+)$/,
  );
  if (ivey) return `商业分析与数字管理方向第 ${ivey[1]} 轮`;
  const mode = round.match(/^(.+) \((Full-time|Part-time)\)$/);
  if (mode)
    return `${roundLabel(mode[1], language)}（${mode[2] === "Full-time" ? "全日制" : "非全日制"}）`;
  const ordinal = round.match(/^(\d+)(?:st|nd|rd|th) round$/i);
  if (ordinal) return `第 ${ordinal[1]} 轮`;
  const scoped = round.match(
    /^(?:International and EU|All applicants) round (\d+)$/i,
  );
  if (scoped) return `第 ${scoped[1]} 轮`;
  return ROUND_ZH[round] || round;
}
