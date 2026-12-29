import { translate } from "./i18n.js";
import { state } from "./state.js";
import { windowIntakeLabel } from "./intake-filter.js";
import { roundLabel } from "./localization.js";

// Translate a UI key against the tracker page's current language, falling back
// to English and then the raw key. Shared by every tracker-page module.
export function t(key) {
  return translate(state.language, key);
}

const APPLICANT_CATEGORY_LABELS = {
  all: { en: "All applicants", zh: "所有申请人" },
  "international-bachelors": {
    en: "International bachelor's degree",
    zh: "境外本科申请人",
  },
  esop: { en: "ESOP scholarship applicants", zh: "ESOP 奖学金申请人" },
  "direct-doctorate": { en: "Direct doctorate applicants", zh: "直博申请人" },
  "swiss-bachelors": {
    en: "Swiss bachelor's degree",
    zh: "瑞士高校本科申请人",
  },
  "requires-uk-study-visa": {
    en: "UK Student visa required",
    zh: "需要英国学生签证",
  },
  "does-not-require-uk-study-visa": {
    en: "No UK Student visa required",
    zh: "无需英国学生签证",
  },
};

export function applicantCategoryText(categories = []) {
  return categories
    .map(
      (category) =>
        state.applicantCategoryLabels[category]?.[state.language] ||
        APPLICANT_CATEGORY_LABELS[category]?.[state.language] ||
        category,
    )
    .join("、");
}

export function roundContext(record) {
  return [
    windowIntakeLabel(record, state.language),
    roundLabel(record.round, state.language),
    applicantCategoryText(record.applicantCategories),
  ]
    .filter(Boolean)
    .join(" · ");
}
