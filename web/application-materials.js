// Loaded only by the signed-in account view. All requests use the account
// bundle's session. This module has no independent auth state or persistence.
const labels = {
  en: {
    title: "Document checklist",
    hint: "Use this list as a guide. Check the official requirements and skip anything you don’t need. No uploads.",
    transcript: "Academic transcripts",
    degree: "Degree or enrolment certificate",
    language: "Language test scores",
    test: "Other test scores (GRE, GMAT)",
    references: "References",
    statement: "Personal statement",
    cv: "CV or résumé",
    portfolio: "Portfolio or writing sample",
    skip: "Skip",
    restore: "Restore",
    skipped: "All skipped",
    ready: "{count} ready",
    saving: "Saving…",
    saved: "Saved",
    retry: "Reload",
    error: "Could not confirm the checklist. Reload to see saved items.",
    conflict: "This round is no longer saved. Reload your favourites.",
  },
  zh: {
    title: "材料清单",
    hint: "以下是常见材料，请按学校官网要求核对。不适用的项目可跳过，无需上传文件。",
    transcript: "成绩单",
    degree: "学位证或在读证明",
    language: "语言成绩",
    test: "其他考试成绩（GRE、GMAT 等）",
    references: "推荐信",
    statement: "个人陈述",
    cv: "个人简历",
    portfolio: "作品集或写作样本",
    skip: "跳过",
    restore: "恢复",
    skipped: "全部跳过",
    ready: "已准备 {count}",
    saving: "正在保存…",
    saved: "已保存",
    retry: "重新加载",
    error: "暂时无法确认材料清单，请重新加载查看保存结果。",
    conflict: "该轮次已从收藏中移除，请重新加载收藏清单。",
  },
};
const materials = [
  "transcript",
  "degree",
  "language",
  "test",
  "references",
  "statement",
  "cv",
  "portfolio",
];

function el(tag, text, className) {
  const node = document.createElement(tag);
  if (text) node.textContent = text;
  if (className) node.className = className;
  return node;
}

function decode(data) {
  if (data === null) return null; // Older account service.
  if (data?.ok !== true || !Array.isArray(data.materials))
    throw new Error("Missing materials");
  const rows = new Map();
  for (const { itemKey, items } of data.materials) {
    if (
      typeof itemKey !== "string" ||
      !itemKey.startsWith("window:") ||
      !items ||
      typeof items !== "object" ||
      Array.isArray(items) ||
      Object.entries(items).some(
        ([key, value]) =>
          !materials.includes(key) || !["ready", "skip"].includes(value),
      )
    )
      throw new Error("Invalid checklist");
    rows.set(itemKey, items);
  }
  return rows;
}

function completion(items, language) {
  const pending = materials.filter((k) => !items[k]);
  const total = materials.filter((k) => items[k] !== "skip").length;
  return {
    ready: total - pending.length,
    total,
    next: (labels[language] || labels.en)[pending[0]],
  };
}

export function createChecklists(request, signal) {
  let view, signature, read, rows, error;
  const expanded = new Set();
  const writes = new Map();
  const saved = new Set();

  // Include started lists outside the current stage filter and visible page.
  // Only report confirmed marks. An unread list has no reliable count.
  function summarize() {
    if (!view?.active()) return;
    if (read || error || !rows) {
      view.onSummary(read ? undefined : null);
      return;
    }
    const lists = new Map();
    for (const [key, items] of rows) {
      if (Object.keys(items).length)
        lists.set(key, completion(items, view.language));
    }
    view.onSummary(lists);
  }

  // Invalidate in-flight reads when the selection changes. A read requested
  // during a write must run after it, or it could undo that write on screen.
  function suspend() {
    view = signature = read = rows = error = null;
    saved.clear();
  }

  async function refresh() {
    if (!view?.active()) return;
    if (writes.size) {
      signature = null;
      return;
    }
    signature = JSON.stringify(view.keys);
    error = null;
    saved.clear();
    const pending = request();
    read = pending;
    if (rows) render();
    try {
      const data = await pending;
      if (read === pending) rows = decode(data);
    } catch {
      if (read === pending) {
        rows = null;
        error = "error";
      }
    } finally {
      if (read === pending) {
        read = null;
        render();
      }
    }
  }

  function mount(next) {
    view = next;
    if (signature !== JSON.stringify(view.keys)) {
      rows = null;
      refresh();
    } else render();
  }

  async function update(itemKey, material, status) {
    if (!view?.active() || !rows || read || error) return;
    const id = itemKey + "/" + material;
    if (writes.has(id)) return;
    const change = { itemKey, material, status };
    writes.set(id, change);
    saved.delete(itemKey);
    paint(itemKey);
    try {
      const result = await request(change);
      if (
        result?.ok !== true ||
        result.itemKey !== itemKey ||
        result.material !== material ||
        result.status !== status
      )
        throw new Error("Unconfirmed material");
      if (rows) {
        const items = rows.get(itemKey) || {};
        if (status === "pending") delete items[material];
        else items[material] = status;
        rows.set(itemKey, items);
        saved.add(itemKey);
      }
      try {
        // No round, user, or checklist data is written to browser storage.
        localStorage.setItem(signal, crypto.randomUUID());
      } catch {
        // The server already confirmed this change.
      }
    } catch (reason) {
      if (view) view.failedKey = itemKey;
      error = reason.message === "favoriteChanged" ? "conflict" : "error";
    } finally {
      writes.delete(id);
      if (!writes.size && !signature) refresh();
      else if (error) render();
      else {
        paint(itemKey);
        summarize();
      }
    }
  }

  function render() {
    if (!view?.active()) return;
    summarize();
    const { section, targets, language } = view;
    const t = labels[language] || labels.en;
    section.querySelector(".materials-error")?.remove();
    if (error) {
      const note = el("div", t[error], "materials-error");
      note.setAttribute("role", "alert");
      const button = el("button", t.retry, "toolbar-button");
      button.type = "button";
      button.disabled = writes.size > 0;
      button.onclick = () => {
        button.disabled = true;
        if (error === "conflict") location.reload();
        else refresh();
      };
      note.append(button);
      const failed = targets.get(view.failedKey);
      (failed || section.querySelector("h2")).after(note);
    }
    for (const [key, target] of targets) {
      if (!rows) target.querySelector(".materials")?.remove();
      else paint(key);
    }
  }

  function paint(key) {
    if (!view?.active() || !rows) return;
    const target = view.targets.get(key);
    if (!target) return;
    const t = labels[view.language] || labels.en;
    const items = rows.get(key) || {};
    let details = target.querySelector("details.materials");
    if (!details) {
      details = el("details", null, "materials");
      const summary = el("summary", t.title);
      const status = el("span", "", "materials-status");
      status.setAttribute("role", "status");
      summary.append(el("span", "", "materials-count"), status);
      details.append(summary);
      details.open = expanded.has(key);
      details.ontoggle = () => {
        if (!details.isConnected) return;
        if (details.open) expanded.add(key);
        else expanded.delete(key);
        paint(key);
      };
      target.append(details);
    }
    const { ready: count, total } = completion(items, view.language);
    details.querySelector(".materials-count").textContent = total
      ? t.ready.replace("{count}", count + "/" + total)
      : t.skipped;
    const saving = [...writes.values()].some(
      (change) => change.itemKey === key,
    );
    details.querySelector(".materials-status").textContent = saving
      ? t.saving
      : !error && saved.has(key)
        ? t.saved
        : "";
    if (!details.open) return;
    // Keep collapsed lists cheap, and preserve keyboard focus when saving.
    if (!details.querySelector(".materials-list")) {
      const list = el("div", null, "materials-list");
      for (const material of materials) {
        const row = el("div", null, "material-row");
        const label = el("label");
        const check = el("input");
        check.type = "checkbox";
        check.value = material;
        check.onclick = (event) => {
          if (check.getAttribute("aria-disabled") === "true")
            event.preventDefault();
        };
        check.onchange = () =>
          update(key, material, check.checked ? "ready" : "pending");
        label.append(check, el("span", t[material]));
        const skip = el("button");
        skip.type = "button";
        skip.dataset.skip = material;
        skip.onclick = () =>
          update(
            key,
            material,
            skip.dataset.skipped === "true" ? "pending" : "skip",
          );
        row.append(label, skip);
        list.append(row);
      }
      details.append(el("p", t.hint, "muted"), list);
    }
    for (const check of details.querySelectorAll("input")) {
      const material = check.value;
      const skip = check.closest(".material-row").querySelector("button");
      const pending = writes.get(key + "/" + material);
      const value = pending?.status || items[material];
      const skipped = value === "skip";
      check.checked = value === "ready";
      // Native disabling would drop keyboard focus on every save. Block
      // activation during the request and leave other materials interactive.
      const busy = Boolean(pending || error || read);
      skip.setAttribute("aria-disabled", String(busy));
      check.disabled = skipped;
      check.setAttribute("aria-disabled", String(busy || skipped));
      skip.dataset.skipped = String(skipped);
      skip.textContent = skipped ? t.restore : t.skip;
      skip.setAttribute("aria-label", skip.textContent + " · " + t[material]);
    }
  }
  return { mount, refresh, suspend };
}
