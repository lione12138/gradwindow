import {
  decryptEmail,
  escapeHtml,
  normalizeLanguage,
  randomToken,
  sha256Hex,
  signedUnsubscribeToken,
  verifyUnsubscribeToken,
} from "./core.js";

// The verified account address is already encrypted on users. Never enroll a
// sitewide subscriber here, or copy an address into a second mailing list.
export async function deadlinePreference(env, user, body) {
  if (body === undefined) {
    const row = await env.DB.prepare(
      "SELECT scope, language FROM user_deadline_reminders WHERE user_id = ?1",
    ).bind(user.id).first();
    return row || { scope: "off", language: normalizeLanguage(user.language) };
  }
  const { scope, language, consent } = body || {};
  if (!["off", "rounds", "all"].includes(scope) ||
      !["en", "zh"].includes(language) ||
      (scope !== "off" && consent !== true)) return null;

  // Rotating the cancellation ID invalidates links from earlier subscriptions.
  // Keep sent_day across preference changes, including disabling and re-enabling.
  await env.DB.prepare(
    `INSERT INTO user_deadline_reminders (user_id, scope, language, cancel_id, updated_at)
       VALUES (?1, ?2, ?3, ?4, ?5)
       ON CONFLICT(user_id) DO UPDATE SET
         scope = excluded.scope, language = excluded.language,
         cancel_id = CASE WHEN excluded.scope = 'off' THEN NULL
                          ELSE coalesce(user_deadline_reminders.cancel_id, excluded.cancel_id) END,
         updated_at = excluded.updated_at`,
  ).bind(user.id, scope, language, scope === "off" ? null : randomToken(), new Date().toISOString()).run();
  return { scope, language };
}

export async function unsubscribeDeadlines(env, url, method) {
  const key = await verifyUnsubscribeToken(url.searchParams.get("token"), env.TOKEN_SIGNING_KEY);
  const prefix = "deadlines:";
  if (!key.startsWith(prefix)) return new Response("Invalid link", { status: 400 });
  // Mail scanners can follow GET links. Only an explicit POST cancels.
  if (method === "POST") {
    const changed = await env.DB.prepare(
      `UPDATE user_deadline_reminders SET scope = 'off', cancel_id = NULL, updated_at = ?2
         WHERE cancel_id = ?1 RETURNING user_id`,
    ).bind(key.slice(prefix.length), new Date().toISOString()).first();
    if (!changed) {
      return new Response("Link no longer active. Check your account settings. / 该链接已失效，请查看个人主页设置。", {
        headers: { "Cache-Control": "no-store", "Content-Type": "text/plain; charset=utf-8" },
      });
    }
  }
  const content = method === "POST"
    ? "<p>Deadline reminders turned off. / 已关闭收藏截止提醒。</p>"
    : '<form method="post"><button type="submit">Stop deadline reminders / 关闭收藏截止提醒</button></form>';
  return new Response(`<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>GradWindow · Deadline reminders</title>
    <style>body{font:1rem/1.6 system-ui;color:#182634;background:#faf9f6;margin:12vh auto;max-width:32rem;padding:1rem}button{font:inherit;color:white;background:#304e70;padding:.6rem 1rem;border:0;border-radius:.3rem}</style>
    <h1>GradWindow</h1>${content}<p>Sitewide opening alerts are separate.<br>全站开放提醒单独设置。</p></html>`,
    { headers: {
      "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store",
      "Referrer-Policy": "no-referrer", "X-Robots-Tag": "noindex",
      "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'",
    } },
  );
}

const DAY = 86400000;
const BATCH = 10;
const isoDay = (ms) => new Date(ms).toISOString().slice(0, 10);

function validDate(day) {
  return typeof day === "string" && /^\d{4}-\d{2}-\d{2}$/.test(day) &&
    Number.isFinite(Date.parse(day)) && isoDay(Date.parse(day)) === day;
}

function parseBatch(payload) {
  const { day, events } = payload || {};
  if (day !== isoDay(Date.now()) || !Array.isArray(events) || !events.length || events.length > 1000)
    return null;
  const ids = new Set();
  const due = [];
  for (const e of events) {
    if (!e || ![e.id, e.universityId, e.school, e.program, e.intake, e.round, e.applicants,
        e.sourceUrl, e.applicationUrl].every(x => typeof x === "string" && x.trim()) ||
        !/^[\w.:-]+$/.test(e.id) || !/^[\w-]+$/.test(e.universityId) || ids.has(e.id) ||
        !/^https:\/\/\S+$/i.test(e.sourceUrl) || !/^https?:\/\/\S+$/i.test(e.applicationUrl) ||
        !validDate(e.opensAt) || !validDate(e.closesAt) || e.opensAt > day ||
        !["on", "before"].includes(e.deadlineSemantics) ||
        (e.cutoffTime && !/^\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})$/.test(e.cutoffTime)))
      return null;
    ids.add(e.id);
    const last = Date.parse(e.closesAt) - (e.deadlineSemantics === "before" ? DAY : 0);
    const days = (last - Date.parse(day)) / DAY;
    if (![1, 7].includes(days)) return null;
    const cutoff = e.cutoffTime ? Date.parse(e.closesAt + "T" + e.cutoffTime) : Infinity;
    if (Number.isNaN(cutoff)) return null;
    // A positive offset can put tomorrow's early cutoff on today's UTC clock.
    if (cutoff > Date.now()) due.push({ ...e, days, cutoff, lastDay: isoDay(last) });
  }
  return due.sort((a,b) => a.days - b.days || a.id.localeCompare(b.id));
}

function digest(events, language, cancel, site) {
  const zh = language === "zh";
  const subject = zh ? `GradWindow · ${events.length} 条收藏申请即将截止`
    : `GradWindow · Upcoming saved deadlines (${events.length})`;
  const account = site.replace(/\/$/, "") + "/#my-account";
  const lines = [zh ? "请以学校官网的时区、申请资格和前置要求为准。" :
    "Check the university's local time, eligibility and prerequisites before applying."];
  const items = [];
  for (const e of events.slice(0, 10)) {
    const school = (zh && e.schoolZh) || e.school;
    const title = `${school} · ${e.program}`;
    const scope = `${e.intake} · ${e.round} · ${e.applicants}`;
    const when = e.deadlineSemantics === "before"
      ? (zh ? `须在 ${e.closesAt} 之前提交，最后可提交日为 ${e.lastDay}`
            : `Submit before ${e.closesAt}. Last eligible day ${e.lastDay}`)
      : (zh ? "截止日期 " : "Deadline ") + e.closesAt + (e.cutoffTime ? " " + e.cutoffTime : "");
    const detail = site.replace(/\/$/, "") + "/#round-" + encodeURIComponent(e.id);
    lines.push([title, scope, when, e.sourceUrl, detail].join("\n"));
    items.push(`<p><strong>${escapeHtml(title)}</strong><br>${escapeHtml(scope)}<br>
      ${escapeHtml(when)}<br><a href="${escapeHtml(e.sourceUrl)}">${zh ? "学校官网" : "Official source"}</a>
      · <a href="${escapeHtml(detail)}">${zh ? "申请详情" : "Round details"}</a></p>`);
  }
  if (events.length > items.length) {
    const count = events.length - items.length;
    const rest = zh ? `另有 ${count} 条，请查看个人主页。` : `See ${count} more in your account.`;
    items.push(`<p>${rest}</p>`);
    lines.push(rest);
  }
  const manage = zh ? "查看收藏和提醒设置" : "View saved items and settings";
  const stop = zh ? "关闭收藏截止提醒" : "Stop saved deadline reminders";
  return {
    subject,
    text: [...lines, manage + "\n" + account, stop + "\n" + cancel].join("\n\n"),
    html: `<p>${lines[0]}</p>${items.join("")}<p><a href="${escapeHtml(account)}">${manage}</a>
      · <a href="${escapeHtml(cancel)}">${stop}</a></p>`,
    headers: { "List-Unsubscribe": `<${cancel}>`, "List-Unsubscribe-Post": "List-Unsubscribe=One-Click" },
  };
}

export async function deliverDeadlineReminders(env, payload, sendEmail) {
  const due = parseBatch(payload);
  if (!due) return null;
  if (!due.length) return { sent: 0, failed: 0, more: false };
  const { day } = payload;
  // Match before pagination so unrelated users cannot starve eligible users.
  const keys = new Set(due.flatMap(e => [`window:${e.id}`, `university:${e.universityId}`]));
  const { results } = await env.DB.prepare(
    `SELECT p.user_id FROM user_deadline_reminders p
       WHERE p.scope <> 'off' AND (p.sent_day IS NULL OR p.sent_day < ?1)
         AND (p.claim_until IS NULL OR p.claim_until < ?2)
         AND EXISTS (SELECT 1 FROM user_favorites f WHERE f.user_id = p.user_id
           AND (p.scope = 'all' OR f.item_key LIKE 'window:%')
           AND f.item_key IN (SELECT value FROM json_each(?3)))
       ORDER BY p.user_id LIMIT ?4`,
  ).bind(day, new Date().toISOString(), JSON.stringify([...keys]), BATCH + 1).all();
  let sent = 0;
  let failed = 0;
  const more = results.length > BATCH;
  for (const { user_id: userId } of results.slice(0, BATCH)) {
    const now = new Date();
    if (isoDay(now) !== day) return { sent, failed: failed + 1, more: false };
    const lease = new Date(now.getTime() + 120000).toISOString();
    const claim = await env.DB.prepare(
      `UPDATE user_deadline_reminders SET claim_until = ?2
         WHERE user_id = ?1 AND scope <> 'off' AND (sent_day IS NULL OR sent_day < ?3)
           AND (claim_until IS NULL OR claim_until < ?4) RETURNING user_id`,
    ).bind(userId, lease, day, now.toISOString()).first();
    if (!claim) continue;
    let delivered = false;
    let release = true;
    try {
      // Re-read consent and current favorites after the claim. A school plus
      // a single round is a union, never two messages or two entries.
      const user = await env.DB.prepare(
        `SELECT u.email_ciphertext, u.email_iv, p.language, p.scope, p.cancel_id,
          (SELECT json_group_array(item_key) FROM user_favorites WHERE user_id = p.user_id) AS favorites
          FROM user_deadline_reminders p JOIN users u ON u.id = p.user_id
          WHERE p.user_id = ?1 AND p.scope <> 'off' AND p.claim_until = ?2`,
      ).bind(userId, lease).first();
      if (!user) continue;
      const saved = new Set(JSON.parse(user.favorites));
      const events = due.filter(e => e.cutoff > Date.now() && (saved.has(`window:${e.id}`) ||
        (user.scope === "all" && saved.has(`university:${e.universityId}`))));
      if (!events.length) continue;
      const token = await signedUnsubscribeToken("deadlines:" + user.cancel_id, env.TOKEN_SIGNING_KEY);
      const cancel = env.API_BASE_URL.replace(/\/$/, "") + "/unsubscribe-deadlines?token=" + encodeURIComponent(token);
      await sendEmail(env, {
        to: await decryptEmail(user.email_ciphertext, user.email_iv, env.EMAIL_ENCRYPTION_KEY),
        idempotencyKey: "deadline-" + await sha256Hex(userId + ":" + day),
        ...digest(events, user.language, cancel, env.PUBLIC_SITE_URL),
      });
      delivered = true;
      sent++;
    } catch {
      failed++;
      // Keep the short lease while the job drains later pages. A permanently
      // failing address must not block unrelated recipients or loop forever.
      release = !more;
    } finally {
      if (release) await env.DB.prepare(
        `UPDATE user_deadline_reminders SET claim_until = NULL, sent_day = coalesce(?3, sent_day)
          WHERE user_id = ?1 AND claim_until = ?2`,
      ).bind(userId, lease, delivered ? day : null).run();
    }
  }
  return { sent, failed, more };
}
