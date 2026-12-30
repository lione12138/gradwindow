import {
  deadlineReminderDate,
  formatDeadlineDate,
} from "./deadline-semantics.js";
import { recordProvenance } from "./window-provenance.js";

const copy = {
  zh: {
    title: "今日关注",
    scope: "单独收藏的轮次",
    due: "临近截止",
    materials: "材料未齐",
    waiting: "等待结果",
    dueHint: "今天至 7 天后截止的官网轮次，按截止时间排序。",
    materialsHint: "只看已开始的清单，跳过的材料不计入总数。",
    waitingHint: "收到学校通知后，点选轮次更新申请进度。",
    dueEmpty: "今天至 7 天后，没有待提交的官网轮次截止。",
    materialsEmpty:
      "已开始的清单里没有待准备项。可在收藏轮次下展开「材料清单」。",
    waitingEmpty: "你还没有将轮次标记为「等待结果」。",
    loading: "正在核对收藏的轮次…",
    unavailable: "暂时无法汇总，请在下方查看收藏和同步状态。",
    noLists: "材料清单暂不可用，请在下方重新加载。",
    today: "今天截止",
    tomorrow: "明天截止",
    days: "{n} 天后截止",
    update: "更新进度",
    more: "再看 {n} 条",
    fewer: "收起",
    next: "待准备",
    prepared: "已准备",
  },
  en: {
    title: "Today’s priorities",
    scope: "Saved rounds only",
    due: "Due soon",
    materials: "Documents",
    waiting: "Waiting",
    dueHint: "Verified open rounds due today or in the next 7 days.",
    materialsHint:
      "Started checklists only. Skipped items do not count towards the total.",
    waitingHint: "Update these rounds when you hear from the university.",
    dueEmpty: "No outstanding verified deadlines today or in the next 7 days.",
    materialsEmpty:
      "No outstanding items on started checklists. Open a saved round’s document checklist to begin.",
    waitingEmpty: "You haven’t marked any rounds as awaiting a decision.",
    loading: "Checking saved rounds…",
    unavailable:
      "Could not load priorities. Check your saved rounds and sync status below.",
    noLists:
      "Document checklists are unavailable. Check your saved rounds below.",
    today: "Due today",
    tomorrow: "Due tomorrow",
    days: "Due in {n} days",
    update: "Update progress",
    more: "Show {n} more",
    fewer: "Show less",
    next: "Next",
    prepared: "Ready",
  },
};

const dayMs = 86400000;
const localDay = (date) =>
  Date.UTC(date.getFullYear(), date.getMonth(), date.getDate());

// Compare exact cutoffs as instants. Date-only deadlines end at local midnight
// after the last eligible day, including when a school says "before".
function endOfRound(record) {
  if (!record.closesAt) return NaN;
  if (record.cutoffTime)
    return Date.parse(record.closesAt + "T" + record.cutoffTime);
  const day = new Date(deadlineReminderDate(record) + "T00:00:00");
  return day.setDate(day.getDate() + 1);
}

export function focusGroups({
  keys,
  records,
  stages,
  checklists,
  now = new Date(),
}) {
  const groups = { due: [], materials: [], waiting: [] };
  const today = localDay(now);
  for (const key of new Set(keys)) {
    if (!key.startsWith("window:")) continue;
    const record = records.get(key.slice(7));
    if (!record) continue;
    const stage = stages.get(key) || "unmarked";
    if (stage === "waiting") groups.waiting.push({ key, record });
    if (!["unmarked", "preparing"].includes(stage)) continue;
    const end = endOfRound(record);
    if (end <= now) continue;
    const list = checklists?.get(key);
    if (list && list.ready < list.total)
      groups.materials.push({
        key,
        record,
        list,
        end: Number.isFinite(end) ? end : Infinity,
      });
    if (
      recordProvenance(record) !== "official" ||
      record.dataStatus !== "official" ||
      !(Date.parse(record.opensAt + "T00:00:00Z") <= today) ||
      !Number.isFinite(end)
    )
      continue;
    const days = (localDay(new Date(end - 1)) - today) / dayMs;
    if (days >= 0 && days <= 7) groups.due.push({ key, record, days, end });
  }
  const earliest = (a, b) => a.end - b.end;
  groups.due.sort(earliest);
  groups.materials.sort(earliest);
  return groups;
}

function node(tag, label, className) {
  const el = document.createElement(tag);
  if (label) el.textContent = label;
  if (className) el.className = className;
  if (tag === "button") el.type = "button";
  return el;
}

function actionRow(group, entry, view, t) {
  const { key, record, list, days } = entry;
  const row = node("button", null, "priority-row");
  row.dataset.focusKey = key;
  const info = node("span", null, "priority-round");
  const { name, context } = view.describe(record);
  info.append(node("strong", name), node("span", context, "muted"));
  const action = node("span", null, "priority-action");
  if (group === "due") {
    const remaining =
      days === 0
        ? t.today
        : days === 1
          ? t.tomorrow
          : t.days.replace("{n}", days);
    action.append(
      node("strong", remaining),
      node(
        "span",
        formatDeadlineDate(record, record.closesAt, view.language),
        "muted",
      ),
    );
  } else if (group === "materials") {
    action.append(
      node("strong", t.prepared + " " + list.ready + "/" + list.total),
      node("span", t.next + " · " + list.next, "muted"),
    );
  } else action.append(node("strong", t.update));
  const arrow = node("span", "→", "priority-arrow");
  arrow.setAttribute("aria-hidden", "true");
  row.append(info, action, arrow);
  row.onclick = () => view.jump(key, group);
  return row;
}

// A session keeps only its tab and page selection across account rerenders.
// A material save refreshes this section without replacing the active checkbox.
export function createFocus() {
  let selected;
  let limit = 3;
  const names = ["due", "materials", "waiting"];
  return function draw(view) {
    const { section, language, stages, checklists, loading } = view;
    const t = copy[language] || copy.en;
    const groups = stages ? focusGroups(view) : null;
    const available = (name) => groups && (name !== "materials" || checklists);
    const current =
      selected ||
      names.find((name) => available(name) && groups[name].length) ||
      "due";
    const header = node("div", null, "priority-heading");
    header.append(node("h2", t.title), node("span", t.scope, "muted"));
    const options = node("div", null, "priority-groups");
    options.setAttribute("role", "group");
    options.setAttribute("aria-label", t.title);
    for (const name of names) {
      const tab = node("button", t[name]);
      tab.dataset.focusGroup = name;
      tab.disabled = !available(name);
      tab.setAttribute("aria-pressed", String(current === name));
      tab.append(
        node("span", tab.disabled ? "—" : String(groups[name].length)),
      );
      tab.onclick = () => {
        selected = name;
        limit = 3;
        draw(view);
        optionsFocus(section, name);
      };
      options.append(tab);
    }
    const rows = available(current) ? groups[current] : [];
    const body = node("div", null, "priority-list");
    let note = t[current + (rows.length ? "Hint" : "Empty")];
    if (!groups) note = loading ? t.loading : t.unavailable;
    else if (current === "materials" && !checklists)
      note = checklists === null ? t.noLists : t.loading;
    body.append(node("p", note, "muted"));
    for (const entry of rows.slice(0, limit))
      body.append(actionRow(current, entry, view, t));
    if (rows.length > 3) {
      const step = Math.min(10, rows.length - limit);
      const more = node(
        "button",
        step > 0 ? t.more.replace("{n}", step) : t.fewer,
        "text-button",
      );
      more.dataset.focusMore = "";
      more.onclick = () => {
        const first = limit;
        limit = step > 0 ? limit + step : 3;
        draw(view);
        if (step > 0) section.querySelectorAll(".priority-row")[first]?.focus();
        else optionsFocus(section, current);
      };
      body.append(more);
    }
    section.setAttribute("aria-label", t.title);
    section.replaceChildren(header, options, body);
  };
}

function optionsFocus(section, name) {
  section
    .querySelector('[data-focus-group="' + name + '"]')
    ?.focus({ preventScroll: true });
}
