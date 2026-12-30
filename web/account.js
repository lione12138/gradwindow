import { state } from "./state.js";
import {
  applicationMaterials,
  applicationProgress,
  applicationStages,
  deadlineReminders,
  openAuthPanel,
  scheduleFavoriteSync,
  setFavorite,
} from "./auth.js";
import { makeElement, makeLink } from "./dom.js";
import { programmeLabel, schoolLabels } from "./localization.js";
import { recordProvenance } from "./window-provenance.js";
import { makeCalendarMenu } from "./calendar-export.js";
import { roundContext } from "./strings.js";
import {
  deadlineReminderDate,
  formatDeadlineDate,
} from "./deadline-semantics.js";
import { getApplicationStatus } from "./status.js";

const copy = {
  en: {
    title: "My application space",
    greeting: "Welcome back",
    subtitle:
      "Save individual rounds to track deadlines, documents and decisions.",
    focusError:
      "Could not load priorities. Your saved rounds are still available below.",
    browse: "Find schools",
    settings: "Account settings",
    schools: "Saved universities",
    projects: "Saved programmes / windows",
    progress: "My progress",
    filter: "Filter by progress",
    allStages: "All stages",
    unmarked: "Not marked",
    preparing: "Preparing",
    submitted: "Submitted",
    waiting: "Awaiting decision",
    admitted: "Admitted",
    rejected: "Not admitted",
    withdrawn: "Withdrawn",
    progressHelp:
      "These labels are for your records only. Marking a round as submitted or later removes it from your to-do list and deadline emails. Calendar dates stay visible.",
    retention:
      "Removing a round pauses its label until you save it again. Choose Not marked to erase the label.",
    noMatches: "No saved rounds at this stage.",
    progressLoading: "Loading your progress…",
    progressError:
      "Could not confirm your progress. Reload to check what was saved.",
    favoriteChanged:
      "This round is no longer saved on your account. Reload your shortlist.",
    saving: "Saving…",
    progressSaved: "Progress saved.",
    checklistError: "Could not load your document checklists.",
    favoriteLimit:
      "Your account syncs up to 500 items. Remove some items to resume syncing. Your previous online list is unchanged.",
    calendar: "My calendar",
    reminders: "Saved deadline emails",
    reminderHelp:
      "Get reminders at your verified account email 7 days and 1 day before the last submission day (UTC). Only open rounds with verified official dates qualify. At most one email per day, separate from sitewide opening alerts.",
    scope: "Include",
    off: "Off",
    rounds: "Saved rounds only",
    all: "Saved rounds and universities",
    language: "Email language",
    preview: "Deadlines in the next 7 days (UTC) · {count}",
    enable: "Turn on emails",
    disable: "Turn off emails",
    save: "Save changes",
    saved: "Email settings saved.",
    reminderError: "Could not load email settings.",
    saveError: "Could not confirm your changes. Please try again.",
    upcoming: "To do in the next 30 days",
    allDates: "All dates in the next 30 days",
    empty:
      "Nothing saved yet. Explore the tracker and save a university or programme to start your shortlist.",
    calendarHelp:
      "Official opening dates and deadlines from your saved universities and programmes. Select a day to see its events.",
    noEvents: "No application events for this selection.",
    allMonth: "Whole month",
    previous: "Previous month",
    next: "Next month",
    today: "Today",
    open: "Opens",
    deadline: "Deadline",
    remove: "Remove",
    source: "Official source",
    profile: "Your plan",
    intake: "Target intake",
    country: "Country / region",
    notSet: "Not set yet",
    signedOut: "Sign in to see your personal homepage",
    signIn: "Sign in / create account",
    loading: "Loading your saved applications…",
    loadError: "Some saved applications could not load. Please retry.",
    retry: "Retry",
    missing: "This saved item is no longer in the published catalogue.",
    official: "Verified official dates",
    predicted: "Unofficial estimate",
    recurring: "Recurring policy",
    review: "Needs review",
    sync: "Saved items sync across your devices.",
    syncError:
      "Cloud sync failed. Your changes are kept on this device. Try again.",
    syncing: "Syncing your saved items…",
    showMore: "Show more",
  },
  zh: {
    title: "我的申请主页",
    greeting: "欢迎回来",
    subtitle: "单独收藏申请轮次，在这里跟进截止日期、申请材料和录取结果。",
    focusError: "暂时无法汇总，可直接查看下方的收藏轮次。",
    browse: "继续找学校",
    settings: "账号设置",
    schools: "收藏的学校",
    projects: "收藏的项目 / 申请窗口",
    progress: "我的进度",
    filter: "按进度筛选",
    allStages: "全部进度",
    unmarked: "未标记",
    preparing: "准备中",
    submitted: "已提交",
    waiting: "等待结果",
    admitted: "已录取",
    rejected: "未录取",
    withdrawn: "已撤回",
    progressHelp:
      "进度由你记录，不会向学校提交申请。只有「未标记」和「准备中」的轮次会保留在待办和截止邮件提醒中。小日历保留全部日期。",
    retention:
      "取消收藏后进度暂停生效，重新收藏会恢复。选择「未标记」可清除记录。",
    noMatches: "没有处于这个阶段的收藏轮次。",
    progressLoading: "正在加载申请进度…",
    progressError: "暂时无法确认申请进度，请重新加载查看保存结果。",
    favoriteChanged: "账号已不再收藏这个轮次，请重新加载收藏清单。",
    saving: "正在保存…",
    progressSaved: "进度已保存。",
    checklistError: "材料清单暂时无法加载。",
    favoriteLimit:
      "最多可同步 500 条收藏。请减少收藏后重试，云端仍保留上次的清单。",
    calendar: "我的小日历",
    reminders: "收藏截止邮件",
    reminderHelp:
      "仅提醒已开放且经官网核验的轮次。按 UTC 日期，在最后可提交日前 7 天和前 1 天发送到已验证的账号邮箱，每天最多一封。此设置独立于全站开放提醒。",
    scope: "提醒范围",
    off: "关闭",
    rounds: "仅单独收藏的轮次",
    all: "收藏的轮次和学校（去重）",
    language: "邮件语言",
    preview: "未来 7 天内截止的轮次（UTC）· {count}",
    enable: "开启邮件提醒",
    disable: "关闭邮件提醒",
    save: "保存更改",
    saved: "已保存邮件设置。",
    reminderError: "暂时无法加载邮件设置。",
    saveError: "暂时无法确认更改，请重试。",
    upcoming: "未来 30 天待办",
    allDates: "未来 30 天全部日程",
    empty:
      "还没有收藏。去申请看板找找心仪的学校和项目，点一下收藏，就会出现在这里。",
    calendarHelp:
      "显示收藏学校及项目已核验的正式开放、截止日期。点击日期查看当天事项。",
    noEvents: "这段时间没有申请事项。",
    allMonth: "整月事项",
    previous: "上个月",
    next: "下个月",
    today: "今天",
    open: "开放申请",
    deadline: "截止申请",
    remove: "取消收藏",
    source: "查看官网",
    profile: "我的申请计划",
    intake: "目标入学季",
    country: "国家 / 地区",
    notSet: "尚未设置",
    signedOut: "登录后查看你的个人主页",
    signIn: "登录 / 注册",
    loading: "正在加载你的收藏…",
    loadError: "部分收藏暂时加载失败，请重试。",
    retry: "重新加载",
    missing: "这条收藏目前不在已发布目录中。",
    official: "已核验精确日期",
    predicted: "非官方预测",
    recurring: "周期性政策",
    review: "待核验",
    sync: "收藏会在你的设备之间同步。",
    syncError: "云端同步失败，修改已保存在当前设备，请重试。",
    syncing: "正在同步收藏…",
    showMore: "显示更多",
  },
};
const text = (key) => copy[state.language]?.[key] || copy.en[key];
const el = (tag, label, className = "") =>
  makeElement(tag, { text: label, className });
const isoToday = () => {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
};
let month = isoToday().slice(0, 7);
let selectedDay = "";
let visibleProjects = 12;
let loadClosed = async () => {};
let loading = false;
let loadError = false;
let reminders = null;
let progress = null;
const progressSignal = "gradwindow:progress-changed";
const materialsSignal = "gradwindow:materials-changed";

function jumpToProject(key, group) {
  if (!progress?.values || !state.favorites.has(key)) return;
  const locate = () =>
    [...document.querySelectorAll("#my-account select[name=stage]")].find(
      (node) => node.dataset.itemKey === key,
    );
  let stage = locate();
  if (!stage) {
    if (progress.filter !== "all" && progress.filter !== stageOf(key))
      progress.filter = "all";
    const keys = [...state.favorites].filter((item) =>
      item.startsWith("window:"),
    );
    visibleProjects = Math.max(visibleProjects, keys.indexOf(key) + 1);
    renderAccount();
    stage = locate();
  }
  const row = stage?.closest(".account-saved-project");
  if (!row) return;
  const list = row.querySelector("details.materials");
  let target = stage;
  if (group === "materials" && list) {
    list.open = true;
    target = list.querySelector("summary");
  } else if (group === "due") {
    target = row.querySelector(".account-programme-title") || stage;
  }
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: "center", behavior: "instant" });
}

function mountFocus(section, keys, records) {
  const session = progress;
  if (!keys.length) return () => {};
  const missing = keys.some((key) => !records.has(key.slice(7)));
  const view = {
    section,
    keys,
    records,
    language: state.language,
    stages: missing && (loading || loadError) ? null : session.values,
    loading:
      session.read ||
      (missing && loading) ||
      ["pending", "syncing"].includes(state.favoriteSyncStatus),
    describe: (record) => ({
      name: programmeName(record),
      context: [schoolName(record), roundContext(record)]
        .filter(Boolean)
        .join(" · "),
    }),
    jump: jumpToProject,
  };
  const active = () =>
    session === progress &&
    section.isConnected &&
    location.hash === "#my-account";
  const draw = () => {
    if (active()) session.drawFocus?.(view);
  };
  if (session.drawFocus) draw();
  else {
    import("./account-focus.js").then(
      ({ createFocus }) => {
        if (!active()) return;
        session.drawFocus = createFocus();
        draw();
      },
      () => {
        if (active()) section.append(el("p", text("focusError"), "muted"));
      },
    );
  }
  return (checklists) => {
    view.checklists = checklists;
    draw();
  };
}

// Keep this module out of the public tracker bundle. Reuse the progress
// session so late reads cannot attach controls to another user's page.
async function mountMaterials(section, targets, keys, onSummary) {
  const session = progress;
  if (!keys.length || state.favoriteSyncStatus !== "synced") {
    session.materials?.suspend();
    return;
  }
  const active = () =>
    session === progress &&
    section.isConnected &&
    location.hash === "#my-account";
  if (!session.materials) {
    try {
      const { createChecklists } = await import("./application-materials.js");
      if (!active()) return;
      session.materials = createChecklists(
        applicationMaterials,
        materialsSignal,
      );
    } catch {
      if (!active()) return;
      const error = el("div", text("checklistError"), "materials-error");
      onSummary(null);
      error.append(button(text("retry"), () => location.reload()));
      section.querySelector("h2").after(error);
      return;
    }
  }
  session.materials.mount({
    onSummary,
    section,
    targets,
    keys,
    active,
    language: state.language,
  });
}

function stageOf(key) {
  return progress?.values?.get(key) || "unmarked";
}

// Calendar entries always keep their official dates. A personal label only
// affects follow-up while the exact round is still saved, even in school mode.
export function pendingEvents(events, favorites, values) {
  if (!values?.size) return events;
  return events.filter(({ record }) => {
    const key = `window:${record.id}`;
    return (
      !favorites.has(key) ||
      ["unmarked", "preparing"].includes(values.get(key) || "unmarked")
    );
  });
}

function syncProgress(keys) {
  if (!progress) {
    progress = { user: state.user.id, token: state.authToken, filter: "all" };
  }
  const model = progress;
  if (!keys.length || state.favoriteSyncStatus !== "synced") {
    model.keys = null;
    model.read = null;
    model.values = null;
    model.error = "";
    if (!keys.length) model.filter = "all";
    return;
  }
  if (model.writing) return;
  const signature = JSON.stringify(keys);
  if (model.keys === signature) return;
  model.keys = signature;
  model.error = "";
  model.message = "";
  model.values = null;
  const read = applicationProgress();
  model.read = read;
  read
    .then(
      (values) => {
        if (model.read === read) model.values = values;
      },
      () => {
        if (model.read === read) model.error = "progressError";
      },
    )
    .finally(() => {
      if (model !== progress || model.read !== read) return;
      model.read = null;
      renderAccount();
    });
}

async function saveStage(model, input, itemKey) {
  if (
    model !== progress ||
    model.writing ||
    !model.values ||
    state.favoriteSyncStatus !== "synced"
  )
    return;
  const stage = input.value;
  if (stage === stageOf(itemKey)) return;
  model.writing = { itemKey, stage };
  model.message = "saving";
  const group = input.closest(".account-card");
  group
    .querySelectorAll("select[name=stage]")
    .forEach((node) => (node.disabled = true));
  group.querySelector(".progress-status").textContent = text("saving");
  try {
    await applicationProgress(model.writing);
    if (model !== progress) return;
    model.values?.set(itemKey, stage);
    model.message = "progressSaved";
    // Other tabs refetch with their own session. No account data in storage.
    try {
      localStorage.setItem(progressSignal, String(Date.now()));
    } catch {
      // The confirmed change is already on the server.
    }
  } catch (error) {
    if (model !== progress) return;
    model.error =
      error.message === "favoriteChanged" ? "favoriteChanged" : "progressError";
    model.values = null;
    model.message = "";
  } finally {
    model.writing = null;
    if (model === progress) {
      const restoreFocus =
        !model.error &&
        (document.activeElement === document.body ||
          document.activeElement === input);
      renderAccount();
      if (restoreFocus) {
        const target = [
          ...document.querySelectorAll("#my-account select[name=stage]"),
        ].find((node) => node.dataset.itemKey === itemKey);
        (
          target ||
          document.querySelector("#my-account select[name=progress-filter]")
        )?.focus({ preventScroll: true });
      }
    }
  }
}

function projectFilter(section, keys) {
  const model = progress;
  if (!keys.length || state.favoriteSyncStatus !== "synced") return keys;
  if (model.read) section.append(el("p", text("progressLoading"), "muted"));
  if (model.error) {
    const error = el("p", text(model.error));
    error.setAttribute("role", "alert");
    section.append(
      error,
      button(text("retry"), () => {
        if (model.error === "favoriteChanged") return location.reload();
        model.keys = null;
        renderAccount();
      }),
    );
  }
  if (!model.values) return keys;
  const bar = el("div", undefined, "account-tabs progress-bar");
  const label = el("label", text("filter"));
  const filter = el("select");
  filter.name = "progress-filter";
  filter.add(new Option(`${text("allStages")} (${keys.length})`, "all"));
  for (const stage of applicationStages) {
    const count = keys.filter((key) => stageOf(key) === stage).length;
    filter.add(new Option(`${text(stage)} (${count})`, stage));
  }
  filter.value = model.filter;
  filter.addEventListener("change", () => {
    model.filter = filter.value;
    visibleProjects = 12;
    renderAccount();
    document
      .querySelector("#my-account select[name=progress-filter]")
      ?.focus({ preventScroll: true });
  });
  const status = el(
    "span",
    model.message ? text(model.message) : "",
    "progress-status",
  );
  status.setAttribute("role", "status");
  label.append(filter);
  bar.append(label, status);
  section.append(bar, el("p", text("progressHelp"), "muted progress-help"));
  const matches =
    model.filter === "all"
      ? keys
      : keys.filter((key) => stageOf(key) === model.filter);
  if (!matches.length) section.append(el("p", text("noMatches")));
  return matches;
}

function stageField(key, name) {
  const model = progress;
  const label = el("label", text("progress"), "progress-field");
  const input = el("select");
  input.name = "stage";
  input.dataset.itemKey = key;
  input.setAttribute("aria-label", `${text("progress")} · ${name}`);
  for (const stage of applicationStages)
    input.add(new Option(text(stage), stage));
  input.value =
    model.writing?.itemKey === key ? model.writing.stage : stageOf(key);
  input.disabled = Boolean(model.writing);
  input.addEventListener("change", () => saveStage(model, input, key));
  label.append(input);
  return label;
}

export function personalEvents(records, favorites) {
  return records
    .filter(
      (record) =>
        recordProvenance(record) === "official" &&
        (favorites.has(`window:${record.id}`) ||
          favorites.has(`university:${record.universityId}`)),
    )
    .flatMap((record) => [
      { type: "open", date: record.opensAt, record },
      { type: "deadline", date: deadlineReminderDate(record), record },
    ])
    .filter((event) => /^\d{4}-\d{2}-\d{2}$/.test(event.date || ""))
    .sort(
      (a, b) =>
        a.date.localeCompare(b.date) || a.record.id.localeCompare(b.record.id),
    );
}

function button(label, action, className = "toolbar-button") {
  const node = el("button", label, className);
  node.type = "button";
  node.addEventListener("click", action);
  return node;
}

function remove(key) {
  setFavorite(key, false);
  renderAccount();
}

function schoolName(school) {
  return schoolLabels(school, state.language).primary;
}

function programmeName(record) {
  return programmeLabel(record.scopeId, record.program, state.language);
}

function schoolLink(school) {
  const link = el("a", schoolName(school));
  link.href = `./?university=${encodeURIComponent(school.id || school.universityId)}&status=all`;
  return link;
}

function card(title, className = "") {
  const section = el("section", undefined, `account-card ${className}`);
  section.append(el("h2", title));
  return section;
}

function eventList(events, limit = 20) {
  const list = el("div", undefined, "account-event-list");
  if (!events.length) list.append(el("p", text("noEvents"), "muted"));
  events.slice(0, limit).forEach((event) => {
    const item = el("article", undefined, "account-event");
    const date = el(
      "time",
      event.type === "deadline"
        ? formatDeadlineDate(
            event.record,
            event.record.closesAt,
            state.language,
          )
        : event.date,
    );
    date.dateTime = event.date;
    const details = el("div");
    details.append(
      el("span", text(event.type), `account-event-type ${event.type}`),
      el("strong", programmeName(event.record)),
      el("small", schoolName(event.record)),
      makeLink(text("source"), event.record.sourceUrl),
    );
    item.append(date, details);
    list.append(item);
  });
  if (events.length > limit)
    list.append(
      button(`${text("showMore")} (${events.length - limit})`, () =>
        list.replaceWith(eventList(events, limit + 30)),
      ),
    );
  return list;
}

export function reminderCount(events, favorites, scope, now = new Date()) {
  const today = now.toISOString().slice(0, 10);
  const day = new Date(`${today}T00:00:00Z`);
  const end = new Date(day.getTime() + 7 * 86400000).toISOString().slice(0, 10);
  const rounds = new Set();
  for (const { type, date, record } of events) {
    if (
      type === "deadline" &&
      date > today &&
      date <= end &&
      (scope === "all" ||
        (scope === "rounds" && favorites.has(`window:${record.id}`))) &&
      getApplicationStatus(record, day) === "open"
    )
      rounds.add(record.id);
  }
  return rounds.size;
}

async function requestReminders(model, settings) {
  model.pending = true;
  model.message = "";
  try {
    model.value = await deadlineReminders(settings);
    model.draft = { ...model.value };
    if (settings) model.message = "saved";
  } catch {
    model.message = settings ? "saveError" : "reminderError";
  }
  model.pending = false;
  // A slow response must not update a different account or a later visit.
  if (model === reminders) model.refresh();
}

function reminderPanel(events) {
  if (!reminders) {
    reminders = { user: state.user.id, token: state.authToken };
    requestReminders(reminders);
  }
  const model = reminders;
  const panel = el("details");
  panel.id = "deadline-reminders";
  model.refresh = () => panel.replaceWith(reminderPanel(events));
  const { value, draft } = model;
  if (!value && !model.message) {
    panel.hidden = true;
    return panel;
  }
  panel.open = Boolean(model.open);
  panel.addEventListener("toggle", () => {
    if (panel.isConnected) model.open = panel.open;
  });
  panel.append(
    el(
      "summary",
      value ? `${text("reminders")} · ${text(value.scope)}` : text("reminders"),
    ),
  );
  if (!value) {
    panel.append(
      el("p", text("reminderError")),
      button(text("retry"), () => {
        requestReminders(model);
        model.refresh();
      }),
    );
    return panel;
  }
  panel.append(el("p", text("reminderHelp"), "muted"));
  const fields = el("div", undefined, "reminder-fields");
  const select = (name, options) => {
    const field = el("label", text(name));
    const input = el("select");
    input.name = name;
    for (const [key, label] of options) input.add(new Option(label, key));
    input.value = draft[name];
    input.addEventListener("change", () => {
      draft[name] = input.value;
      model.message = "";
      update();
    });
    field.append(input);
    fields.append(field);
    return input;
  };
  const scope = select(
    "scope",
    ["off", "rounds", "all"].map((key) => [key, text(key)]),
  );
  const language = select("language", [
    ["en", "English"],
    ["zh", "中文"],
  ]);
  const preview = el("p");
  preview.setAttribute("aria-live", "polite");
  const status = el("span");
  status.setAttribute("role", "status");
  const submit = button("", () => {
    if (model !== reminders || model.pending) return;
    requestReminders(model, draft);
    update();
  });
  const controls = el("div", undefined, "account-tabs");
  controls.append(submit, status);
  panel.append(fields, preview, controls);
  function update() {
    const off = draft.scope === "off";
    scope.disabled = model.pending;
    language.disabled = model.pending || off;
    submit.disabled =
      model.pending ||
      (value.scope === draft.scope &&
        (off || value.language === draft.language));
    submit.textContent = text(
      off && value.scope !== "off"
        ? "disable"
        : value.scope === "off"
          ? "enable"
          : "save",
    );
    preview.hidden = off || !events;
    if (!preview.hidden)
      preview.textContent = text("preview").replace(
        "{count}",
        reminderCount(events, state.favorites, draft.scope),
      );
    status.textContent = model.message ? text(model.message) : "";
  }
  update();
  return panel;
}

function renderCalendar(events) {
  const section = card(text("calendar"), "account-calendar");
  section.append(el("p", text("calendarHelp"), "muted"));
  const toolbar = el("div", undefined, "account-calendar-toolbar");
  const changeMonth = (offset) => {
    const date = new Date(`${month}-01T00:00:00Z`);
    date.setUTCMonth(date.getUTCMonth() + offset);
    month = date.toISOString().slice(0, 7);
    selectedDay = "";
    renderAccount();
  };
  const prev = button("‹", () => changeMonth(-1));
  prev.setAttribute("aria-label", text("previous"));
  const next = button("›", () => changeMonth(1));
  next.setAttribute("aria-label", text("next"));
  toolbar.append(
    prev,
    el(
      "h3",
      new Intl.DateTimeFormat(state.language === "zh" ? "zh-CN" : "en", {
        year: "numeric",
        month: "long",
        timeZone: "UTC",
      }).format(new Date(`${month}-01T00:00:00Z`)),
    ),
    next,
    button(text("today"), () => {
      month = isoToday().slice(0, 7);
      selectedDay = isoToday();
      renderAccount();
    }),
  );
  section.append(toolbar);
  const grid = el("div", undefined, "account-calendar-grid");
  (state.language === "zh"
    ? ["一", "二", "三", "四", "五", "六", "日"]
    : ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]
  ).forEach((day) => grid.append(el("span", day, "account-weekday")));
  const date = new Date(`${month}-01T00:00:00Z`);
  const offset = (date.getUTCDay() + 6) % 7;
  for (let index = 0; index < offset; index++) grid.append(el("span"));
  while (date.toISOString().startsWith(month)) {
    const iso = date.toISOString().slice(0, 10);
    const daily = events.filter((event) => event.date === iso);
    const day = button(
      String(date.getUTCDate()),
      () => {
        selectedDay = iso;
        renderAccount();
      },
      "account-day",
    );
    day.setAttribute("aria-label", `${iso} · ${daily.length}`);
    day.setAttribute("aria-pressed", String(selectedDay === iso));
    if (iso === isoToday()) day.setAttribute("aria-current", "date");
    if (daily.length)
      day.append(el("small", `${daily.length}`, "account-day-count"));
    grid.append(day);
    date.setUTCDate(date.getUTCDate() + 1);
  }
  section.append(
    grid,
    button(
      text("allMonth"),
      () => {
        selectedDay = "";
        renderAccount();
      },
      "text-button",
    ),
    el("h3", selectedDay || month),
    eventList(
      events.filter((event) =>
        selectedDay ? event.date === selectedDay : event.date.startsWith(month),
      ),
    ),
  );
  return section;
}

export function renderAccount() {
  if (
    progress &&
    (progress.user !== state.user?.id || progress.token !== state.authToken)
  ) {
    progress.materials?.suspend();
    progress = null;
    visibleProjects = 12;
    document.getElementById("my-account")?.replaceChildren();
  }
  if (
    reminders &&
    (reminders.user !== state.user?.id || reminders.token !== state.authToken)
  )
    reminders = null;
  const root = document.getElementById("my-account");
  if (!root || root.hidden) return;
  root.replaceChildren();
  if (!state.user) {
    root.append(
      el("h1", text("signedOut")),
      button(text("signIn"), () => openAuthPanel()),
      button(text("browse"), () => {
        location.hash = "application-board";
      }),
    );
    return;
  }
  const savedSchools = [...state.favorites].filter((key) =>
    key.startsWith("university:"),
  );
  const savedProjects = [...state.favorites].filter((key) =>
    key.startsWith("window:"),
  );
  const hero = el("header", undefined, "account-hero");
  const welcome = el("div");
  welcome.append(
    el(
      "span",
      [text("greeting"), state.user.displayName]
        .filter(Boolean)
        .join(state.language === "zh" ? "，" : ", "),
      "section-kicker",
    ),
    el("h1", text("title")),
  );
  if (!savedProjects.length) welcome.append(el("p", text("subtitle")));
  const actions = el("div", undefined, "account-tabs");
  actions.append(
    button(
      text("browse"),
      () => {
        location.hash = "application-board";
      },
      "primary-button",
    ),
    button(text("settings"), () => openAuthPanel("", true)),
  );
  hero.append(welcome, actions);
  root.append(hero);
  const sync = el(
    "p",
    text(
      state.favorites.size > 500
        ? "favoriteLimit"
        : state.favoriteSyncStatus === "error"
          ? "syncError"
          : ["pending", "syncing"].includes(state.favoriteSyncStatus)
            ? "syncing"
            : "sync",
    ),
    "muted",
  );
  sync.id = "account-sync-status";
  sync.setAttribute("role", "status");
  const synced =
    state.favoriteSyncStatus === "synced" && state.favorites.size <= 500;
  if (!synced) root.append(sync);
  if (state.favoriteSyncStatus === "error" && state.favorites.size <= 500)
    root.append(button(text("retry"), scheduleFavoriteSync));
  if (loading) root.append(el("p", text("loading"), "muted"));
  if (loadError)
    root.append(
      el("p", text("loadError")),
      button(text("retry"), loadAccountRecords),
    );
  syncProgress(savedProjects);
  const events = personalEvents(state.data, state.favorites);
  const pending = pendingEvents(events, state.favorites, progress.values);
  const today = isoToday();
  const end = new Date(`${today}T00:00:00Z`);
  end.setUTCDate(end.getUTCDate() + 30);
  const upcoming = pending.filter(
    (event) =>
      event.date >= today && event.date <= end.toISOString().slice(0, 10),
  );
  const uncertain =
    progress.read || progress.error || state.favoriteSyncStatus !== "synced";
  const upcomingLabel = uncertain ? "allDates" : "upcoming";
  const stats = el("div", undefined, "account-stats");
  [
    [savedSchools.length, "schools"],
    [savedProjects.length, "projects"],
    [upcoming.length, upcomingLabel],
  ].forEach(([count, label]) => {
    const stat = el("div");
    stat.append(el("strong", count), el("span", text(label)));
    stats.append(stat);
  });
  const focus = el("section");
  focus.id = "account-focus";
  if (savedProjects.length) root.append(focus);
  if (synced) stats.append(sync);
  root.append(stats);
  root.append(reminderPanel(uncertain ? null : pending));
  const columns = el("div", undefined, "account-columns");
  const left = el("div", undefined, "account-main-column");
  const right = el("div", undefined, "account-side-column");
  const schools = card(text("schools"));
  if (!savedSchools.length) schools.append(el("p", text("empty"), "muted"));
  savedSchools.forEach((key) => {
    const school = state.universityById.get(key.slice(11));
    const item = el("div", undefined, "account-saved-school");
    item.append(
      school ? schoolLink(school) : el("span", text("missing")),
      button(text("remove"), () => remove(key), "text-button"),
    );
    schools.append(item);
  });
  left.append(schools);
  const projects = card(text("projects"));
  if (!savedProjects.length) projects.append(el("p", text("empty"), "muted"));
  const recordMap = new Map(state.data.map((record) => [record.id, record]));
  const matches = projectFilter(projects, savedProjects);
  const targets = new Map();
  matches.slice(0, visibleProjects).forEach((key) => {
    const record = recordMap.get(key.slice(7));
    const item = el("article", undefined, "account-saved-project");
    if (record) {
      const context = roundContext(record);
      item.setAttribute(
        "aria-label",
        `${programmeName(record)} · ${schoolName(record)} · ${context}`,
      );
      item.append(
        el("span", text(recordProvenance(record)), "account-provenance"),
        makeLink(
          programmeName(record),
          record.applicationUrl,
          "account-programme-title",
        ),
        schoolLink(record),
        el("p", context, "muted"),
        el(
          "p",
          `${text("open")}: ${record.opensAt || "—"} · ${text("deadline")}: ${formatDeadlineDate(record, record.closesAt || "—", state.language)}`,
        ),
      );
      const controls = el("div", undefined, "account-tabs");
      if (progress.values)
        controls.append(
          stageField(key, `${programmeName(record)} · ${context}`),
        );
      if (recordProvenance(record) === "official")
        controls.append(makeCalendarMenu(record, { notes: [context] }));
      controls.append(
        makeLink(text("source"), record.sourceUrl),
        button(text("remove"), () => remove(key), "text-button"),
      );
      item.append(controls);
    } else {
      item.append(
        el("p", text(loading ? "loading" : "missing")),
        ...(progress.values && !loading ? [stageField(key, key.slice(7))] : []),
        button(text("remove"), () => remove(key), "text-button"),
      );
    }
    if (record || !loading) targets.set(key, item);
    projects.append(item);
  });
  if (matches.length > visibleProjects)
    projects.append(
      button(text("showMore"), () => {
        visibleProjects += 20;
        renderAccount();
      }),
    );
  if (progress.values)
    projects.append(el("p", text("retention"), "muted progress-help"));
  left.append(projects);
  const next = card(text(upcomingLabel));
  next.append(eventList(upcoming, 8));
  left.append(next);
  right.append(renderCalendar(events));
  const plan = card(text("profile"));
  plan.append(
    el("p", `${text("intake")}: ${state.user.targetIntake || text("notSet")}`),
    el("p", `${text("country")}: ${state.user.country || text("notSet")}`),
    button(text("settings"), () => openAuthPanel("", true)),
  );
  right.append(plan);
  columns.append(left, right);
  root.append(columns);
  const onSummary = mountFocus(focus, savedProjects, recordMap);
  mountMaterials(projects, targets, savedProjects, onSummary);
}

async function loadAccountRecords() {
  if (loading || !state.user) return;
  loading = true;
  loadError = false;
  renderAccount();
  try {
    await loadClosed();
  } catch {
    loadError = true;
  } finally {
    loading = false;
    renderAccount();
  }
}

export function openAccountHome() {
  location.hash = "my-account";
  updateView();
}

function updateView() {
  const active = location.hash === "#my-account";
  if (!active) {
    reminders = null;
    if (progress) {
      progress.keys = null;
      progress.drawFocus = null;
    }
    progress?.materials?.suspend();
  }
  document.body.classList.toggle("account-view", active);
  document.getElementById("my-account").hidden = !active;
  if (active) {
    renderAccount();
    loadAccountRecords();
  }
}

export function setupAccount(ensureClosedRecords) {
  loadClosed = ensureClosedRecords;
  const section = el("section", undefined, "account-home");
  section.id = "my-account";
  section.hidden = true;
  document.querySelector("main").prepend(section);
  window.addEventListener("hashchange", updateView);
  window.addEventListener("storage", (event) => {
    if (event.key === materialsSignal) progress?.materials?.refresh();
    if (event.key !== progressSignal || !progress) return;
    progress.keys = null;
    renderAccount();
  });
  window.addEventListener("accountchange", () => {
    renderAccount();
    if (
      location.hash === "#my-account" &&
      (!state.closedLoaded || !state.supplementLoaded) &&
      !loadError
    )
      loadAccountRecords();
  });
  updateView();
}
