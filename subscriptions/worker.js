import {
  allowedOrigin,
  decryptEmail,
  encryptEmail,
  escapeHtml,
  hmacHex,
  normalizeEmail,
  normalizeLanguage,
  randomToken,
  sha256Hex,
  signedUnsubscribeToken,
  verifyUnsubscribeToken,
} from "./core.js";
import { setPassword, verifyPassword, validPassword, passwordAuthConfigured } from "./passwords.js";
import {
  deadlinePreference,
  deliverDeadlineReminders,
  unsubscribeDeadlines,
} from "./deadline-reminders.js";

const JSON_HEADERS = {
  "Content-Type": "application/json; charset=utf-8",
  "Cache-Control": "private, no-store",
  "X-Content-Type-Options": "nosniff",
};
const MAX_EVENTS = 1000;
const MAX_SENDS_PER_REQUEST = 80;
const MAX_DIGEST_GROUPS = 8;
const MAX_SQL_VALUES = 90;
const AUTH_CODE_TTL_MS = 10 * 60 * 1000;
const AUTH_SESSION_TTL_MS = 30 * 24 * 60 * 60 * 1000;

async function authPayload(request) {
  const reader = request.body?.getReader();
  if (!reader) throw new Error("missing body");
  const chunks = [];
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > 4096) {
      await reader.cancel();
      throw new Error("body too large");
    }
    chunks.push(value);
  }
  const bytes = new Uint8Array(size);
  let offset = 0;
  for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.byteLength; }
  const payload = JSON.parse(new TextDecoder().decode(bytes));
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) throw new Error("invalid body");
  return payload;
}

function corsHeaders(request, env) {
  const origin = allowedOrigin(
    request.headers.get("Origin"),
    env.ALLOWED_ORIGINS,
  );
  return origin
    ? {
        "Access-Control-Allow-Origin": origin,
        "Access-Control-Allow-Headers": "Content-Type, Authorization, X-GradWindow-Visitor",
        "Access-Control-Allow-Methods": "GET, POST, PATCH, PUT, OPTIONS",
        Vary: "Origin",
      }
    : {};
}

function jsonResponse(request, env, body, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { ...JSON_HEADERS, ...corsHeaders(request, env) },
  });
}

function turnstileHostnames(env) {
  return new Set(
    String(env.ALLOWED_ORIGINS || "")
      .split(",")
      .map((origin) => {
        try {
          return new URL(origin.trim()).hostname;
        } catch {
          return "";
        }
      })
      .filter(Boolean),
  );
}

async function verifyTurnstile(token, request, env, expectedAction) {
  if (!env.TURNSTILE_SECRET_KEY) return true;
  if (!token) return false;
  const remoteIp = request.headers.get("CF-Connecting-IP") || "";
  const response = await fetch(
    "https://challenges.cloudflare.com/turnstile/v0/siteverify",
    {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body: new URLSearchParams({
        secret: env.TURNSTILE_SECRET_KEY,
        response: token,
        ...(remoteIp ? { remoteip: remoteIp } : {}),
      }),
    },
  );
  if (!response.ok) return false;
  const result = await response.json();
  return (
    result.success === true &&
    result.action === expectedAction &&
    turnstileHostnames(env).has(result.hostname)
  );
}

async function secretsEqual(provided, expected) {
  if (!provided || !expected) return false;
  const encoder = new TextEncoder();
  const [providedHash, expectedHash] = await Promise.all([
    crypto.subtle.digest("SHA-256", encoder.encode(provided)),
    crypto.subtle.digest("SHA-256", encoder.encode(expected)),
  ]);
  if (typeof crypto.subtle.timingSafeEqual === "function") {
    return crypto.subtle.timingSafeEqual(providedHash, expectedHash);
  }
  const providedBytes = new Uint8Array(providedHash);
  const expectedBytes = new Uint8Array(expectedHash);
  let difference = 0;
  for (let index = 0; index < providedBytes.length; index += 1) {
    difference |= providedBytes[index] ^ expectedBytes[index];
  }
  return difference === 0;
}

function normalizeVisitorId(value) {
  const visitorId = String(value || "").trim();
  if (!/^[A-Za-z0-9-]{16,160}$/.test(visitorId)) {
    throw new Error("invalid visitor");
  }
  return visitorId;
}

function normalizeProposalText(value, maxLength, required = true) {
  const text = String(value || "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if ((required && text.length < 4) || text.length > maxLength) {
    throw new Error("invalid proposal text");
  }
  return text;
}

function normalizeUniversityId(value) {
  const universityId = String(value || "").trim();
  if (!/^[a-z0-9-]{2,180}$/.test(universityId)) {
    throw new Error("invalid university");
  }
  return universityId;
}

function normalizeCommentText(value, maxLength, required = true) {
  const text = String(value || "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if ((required && text.length < 2) || text.length > maxLength) {
    throw new Error("invalid comment text");
  }
  return text;
}

function normalizeProfileText(value, maxLength) {
  const text = String(value || "")
    .replace(/[\u0000-\u001f\u007f]/g, " ")
    .replace(/\s+/g, " ")
    .trim();
  if (text.length > maxLength) throw new Error("invalid profile text");
  return text;
}

function normalizeFavoriteKey(value) {
  const itemKey = String(value || "").trim();
  if (!/^(?:window:[A-Za-z0-9._:-]{2,320}|university:[A-Za-z0-9._:-]{2,220})$/.test(itemKey)) {
    throw new Error("invalid favorite");
  }
  return itemKey;
}

function authSecret(env) {
  return String(env.AUTH_SECRET_KEY || "").trim();
}

function publicUser(row) {
  return {
    id: row.id,
    displayName: row.display_name || "",
    language: row.language || "en",
    country: row.country || "",
    targetIntake: row.target_intake || "",
  };
}

function randomSixDigitCode() {
  const value = crypto.getRandomValues(new Uint32Array(1))[0] % 1_000_000;
  return String(value).padStart(6, "0");
}

async function authCodeEmail(language, code) {
  if (language === "zh") {
    return {
      subject: "你的 GradWindow 登录验证码",
      text: `你的 GradWindow 登录验证码是：${code}\n\n验证码 10 分钟内有效。如果不是你本人操作，请忽略本邮件。`,
      html: `<p>你的 GradWindow 登录验证码是：</p>
        <p style="font-size:28px;font-weight:700;letter-spacing:0.12em">${escapeHtml(code)}</p>
        <p>验证码 10 分钟内有效。如果不是你本人操作，请忽略本邮件。</p>`,
    };
  }
  return {
    subject: "Your GradWindow login code",
    text: `Your GradWindow login code is: ${code}\n\nThis code expires in 10 minutes. If you did not request it, ignore this email.`,
    html: `<p>Your GradWindow login code is:</p>
      <p style="font-size:28px;font-weight:700;letter-spacing:0.12em">${escapeHtml(code)}</p>
      <p>This code expires in 10 minutes. If you did not request it, ignore this email.</p>`,
  };
}

async function sessionUser(request, env) {
  const header = request.headers.get("Authorization") || "";
  const match = header.match(/^Bearer\s+(.+)$/i);
  if (!match) return null;
  const sessionHash = await sha256Hex(match[1]);
  const row = await env.DB.prepare(
    `SELECT u.id, u.display_name, u.language, u.country, u.target_intake
       FROM auth_sessions s
       JOIN users u ON u.id = s.user_id
      WHERE s.session_hash = ?1
        AND s.expires_at > ?2`,
  ).bind(sessionHash, new Date().toISOString()).first();
  return row || null;
}

async function requireUser(request, env) {
  const user = await sessionUser(request, env);
  if (!user) return null;
  return user;
}

async function consumeRoadmapRateLimit(env, scope, keyHash, maximum, windowMs) {
  const bucket = Math.floor(Date.now() / windowMs);
  const current = await env.DB.prepare(
    `INSERT INTO roadmap_rate_limits (scope, key_hash, bucket, count, updated_at)
     VALUES (?1, ?2, ?3, 1, ?4)
     ON CONFLICT(scope, key_hash, bucket) DO UPDATE SET
       count = count + 1,
       updated_at = excluded.updated_at
     RETURNING count`,
  ).bind(scope, keyHash, bucket, new Date().toISOString()).first();
  return current.count <= maximum;
}

async function roadmapIdentity(request, env, payload = {}) {
  if (!env.ROADMAP_VOTER_HASH_KEY) throw new Error("roadmap unavailable");
  const visitorId = normalizeVisitorId(
    payload.visitorId || request.headers.get("X-GradWindow-Visitor"),
  );
  const visitorHash = await hmacHex(env.ROADMAP_VOTER_HASH_KEY, visitorId);
  const ip = request.headers.get("CF-Connecting-IP") || "";
  const ipHash = ip ? await hmacHex(env.ROADMAP_VOTER_HASH_KEY, ip) : "";
  return { visitorHash, ipHash };
}

function roadmapProposal(row) {
  return {
    id: row.id,
    source: row.source,
    title: { en: row.title_en, zh: row.title_zh || row.title_en },
    description: {
      en: row.description_en || "",
      zh: row.description_zh || row.description_en || "",
    },
    status: row.status || "planned",
    progress: row.progress || 0,
    votes: Number(row.votes || 0),
    viewerVoted: Boolean(row.viewer_voted),
  };
}

async function listRoadmap(request, env) {
  let visitorHash = "";
  try {
    visitorHash = (await roadmapIdentity(request, env)).visitorHash;
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const rows = await env.DB.prepare(
    `SELECT p.id, p.source, p.title_en, p.title_zh, p.description_en,
            p.description_zh, p.status, p.progress,
            COUNT(v.proposal_id) AS votes,
            MAX(CASE WHEN v.visitor_hash = ?1 THEN 1 ELSE 0 END) AS viewer_voted
       FROM roadmap_proposals p
       LEFT JOIN roadmap_votes v ON v.proposal_id = p.id
      WHERE p.hidden_at IS NULL
      GROUP BY p.id
      ORDER BY CASE p.source WHEN 'owner' THEN 0 ELSE 1 END,
               votes DESC, p.created_at ASC`,
  ).bind(visitorHash).all();
  return jsonResponse(request, env, {
    proposals: (rows.results || []).map(roadmapProposal),
  });
}

async function roadmapAdminStats(request, env) {
  const expected = String(env.ROADMAP_ADMIN_API_KEY || "").trim();
  if (
    !expected ||
    !(await secretsEqual(
      request.headers.get("Authorization"),
      `Bearer ${expected}`,
    ))
  ) {
    return jsonResponse(request, env, { ok: false }, 401);
  }
  const [summary, proposals] = await Promise.all([
    env.DB.prepare(
      `SELECT COUNT(v.proposal_id) AS total_votes,
              COUNT(DISTINCT v.visitor_hash) AS unique_voters,
              MIN(v.created_at) AS first_vote_at,
              MAX(v.created_at) AS last_vote_at
         FROM roadmap_proposals p
         LEFT JOIN roadmap_votes v ON v.proposal_id = p.id
        WHERE p.hidden_at IS NULL`,
    ).first(),
    env.DB.prepare(
      `SELECT p.id, p.source, p.title_en, p.title_zh,
              COUNT(v.proposal_id) AS votes,
              MIN(v.created_at) AS first_vote_at,
              MAX(v.created_at) AS last_vote_at
         FROM roadmap_proposals p
         LEFT JOIN roadmap_votes v ON v.proposal_id = p.id
        WHERE p.hidden_at IS NULL
        GROUP BY p.id
        ORDER BY votes DESC, p.created_at ASC`,
    ).all(),
  ]);
  const response = jsonResponse(request, env, {
    summary: {
      totalVotes: Number(summary?.total_votes || 0),
      uniqueVoters: Number(summary?.unique_voters || 0),
      firstVoteAt: summary?.first_vote_at || null,
      lastVoteAt: summary?.last_vote_at || null,
    },
    proposals: (proposals.results || []).map((row) => ({
      id: row.id,
      title: { en: row.title_en, zh: row.title_zh || row.title_en },
      source: row.source,
      votes: Number(row.votes || 0),
      firstVoteAt: row.first_vote_at || null,
      lastVoteAt: row.last_vote_at || null,
    })),
  });
  response.headers.set("Cache-Control", "private, no-store");
  return response;
}

async function voteForRoadmapProposal(request, env) {
  if (!allowedOrigin(request.headers.get("Origin"), env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const proposalId = String(payload.proposalId || "");
  if (!/^[a-z0-9-]{3,100}$/.test(proposalId)) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let identity;
  try {
    identity = await roadmapIdentity(request, env, payload);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const [visitorAllowed, ipAllowed] = await Promise.all([
    consumeRoadmapRateLimit(env, "vote-visitor", identity.visitorHash, 20, 60 * 60_000),
    identity.ipHash
      ? consumeRoadmapRateLimit(env, "vote-ip", identity.ipHash, 100, 60 * 60_000)
      : true,
  ]);
  if (!visitorAllowed || !ipAllowed) return jsonResponse(request, env, { ok: false }, 429);
  try {
    await env.DB.prepare(
      `INSERT INTO roadmap_votes (proposal_id, visitor_hash, created_at)
       SELECT id, ?2, ?3 FROM roadmap_proposals
        WHERE id = ?1 AND hidden_at IS NULL`,
    ).bind(proposalId, identity.visitorHash, new Date().toISOString()).run();
    const vote = await env.DB.prepare(
      `SELECT 1 FROM roadmap_votes WHERE proposal_id = ?1 AND visitor_hash = ?2`,
    ).bind(proposalId, identity.visitorHash).first();
    if (!vote) return jsonResponse(request, env, { ok: false }, 404);
  } catch {
    return jsonResponse(request, env, { ok: false, duplicate: true }, 409);
  }
  return jsonResponse(request, env, { ok: true });
}

async function createRoadmapProposal(request, env) {
  if (!allowedOrigin(request.headers.get("Origin"), env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  if (
    !(await verifyTurnstile(
      payload.turnstileToken,
      request,
      env,
      "turnstile-spin-v1",
    ))
  ) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let identity;
  let title;
  let description;
  try {
    identity = await roadmapIdentity(request, env, payload);
    title = normalizeProposalText(payload.title, 100);
    description = normalizeProposalText(payload.description, 400, false);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const [visitorAllowed, ipAllowed] = await Promise.all([
    consumeRoadmapRateLimit(env, "proposal-visitor", identity.visitorHash, 3, 24 * 60 * 60_000),
    identity.ipHash
      ? consumeRoadmapRateLimit(env, "proposal-ip", identity.ipHash, 12, 24 * 60 * 60_000)
      : true,
  ]);
  if (!visitorAllowed || !ipAllowed) return jsonResponse(request, env, { ok: false }, 429);
  const id = `community-${crypto.randomUUID().replaceAll("-", "")}`;
  const now = new Date().toISOString();
  await env.DB.prepare(
    `INSERT INTO roadmap_proposals (
       id, source, title_en, title_zh, description_en, description_zh,
       status, progress, created_at, hidden_at
     ) VALUES (?1, 'community', ?2, ?2, ?3, ?3, 'planned', 0, ?4, NULL)`,
  ).bind(id, title, description, now).run();
  return jsonResponse(request, env, { ok: true, id });
}

async function requestAuthCode(request, env) {
  const origin = request.headers.get("Origin");
  if (!allowedOrigin(origin, env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  if (!authSecret(env)) return jsonResponse(request, env, { ok: false }, 503);
  let payload;
  try {
    payload = await authPayload(request);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  if (
    !(await verifyTurnstile(
      payload.turnstileToken,
      request,
      env,
      "auth-login",
    ))
  ) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let email;
  try {
    email = normalizeEmail(payload.email);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const language = normalizeLanguage(payload.language);
  const emailHash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const ip = request.headers.get("CF-Connecting-IP") || "";
  const ipHash = ip && env.ROADMAP_VOTER_HASH_KEY
    ? await hmacHex(env.ROADMAP_VOTER_HASH_KEY, ip)
    : "";
  const [emailAllowed, ipAllowed] = await Promise.all([
    consumeRoadmapRateLimit(env, "auth-email", emailHash, 5, 60 * 60_000),
    ipHash ? consumeRoadmapRateLimit(env, "auth-ip", ipHash, 30, 60 * 60_000) : true,
  ]);
  if (!emailAllowed || !ipAllowed) {
    return jsonResponse(request, env, { ok: false }, 429);
  }
  const recent = await env.DB.prepare(
    `SELECT created_at FROM auth_login_codes
      WHERE email_hash = ?1 AND consumed_at IS NULL
      ORDER BY created_at DESC
      LIMIT 1`,
  ).bind(emailHash).first();
  if (recent?.created_at && Date.now() - new Date(recent.created_at).getTime() < 60_000) {
    return jsonResponse(request, env, { ok: true });
  }
  const encrypted = await encryptEmail(email, env.EMAIL_ENCRYPTION_KEY);
  const code = randomSixDigitCode();
  const now = new Date();
  const expires = new Date(now.getTime() + AUTH_CODE_TTL_MS);
  const codeHash = await hmacHex(authSecret(env), `${emailHash}:${code}`);
  await env.DB.prepare(
    `INSERT INTO auth_login_codes (
       id, email_hash, email_ciphertext, email_iv, language, code_hash,
       expires_at, consumed_at, created_at
     ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, NULL, ?8)`,
  ).bind(
    `code-${crypto.randomUUID().replaceAll("-", "")}`,
    emailHash,
    encrypted.ciphertext,
    encrypted.iv,
    language,
    codeHash,
    expires.toISOString(),
    now.toISOString(),
  ).run();
  await sendEmail(env, {
    to: email,
    ...(await authCodeEmail(language, code)),
  });
  return jsonResponse(request, env, { ok: true });
}

async function verifyAuthCode(request, env) {
  const origin = request.headers.get("Origin");
  if (!allowedOrigin(origin, env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  if (!authSecret(env)) return jsonResponse(request, env, { ok: false }, 503);
  let payload;
  try {
    payload = await authPayload(request);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let email;
  const code = String(payload.code || "").replace(/\D/g, "");
  if (code.length !== 6) return jsonResponse(request, env, { ok: false }, 400);
  try {
    email = normalizeEmail(payload.email);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const emailHash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const ip = request.headers.get("CF-Connecting-IP") || "";
  const ipHash =
    ip && env.ROADMAP_VOTER_HASH_KEY
      ? await hmacHex(env.ROADMAP_VOTER_HASH_KEY, ip)
      : "";
  const [emailAllowed, ipAllowed] = await Promise.all([
    consumeRoadmapRateLimit(
      env,
      "auth-verify-email",
      emailHash,
      10,
      AUTH_CODE_TTL_MS,
    ),
    ipHash
      ? consumeRoadmapRateLimit(
          env,
          "auth-verify-ip",
          ipHash,
          60,
          AUTH_CODE_TTL_MS,
        )
      : true,
  ]);
  if (!emailAllowed || !ipAllowed) {
    return jsonResponse(request, env, { ok: false }, 429);
  }
  const codeHash = await hmacHex(authSecret(env), `${emailHash}:${code}`);
  const now = new Date().toISOString();
  const challenge = await env.DB.prepare(
    `SELECT id, email_ciphertext, email_iv, language
       FROM auth_login_codes
      WHERE email_hash = ?1
        AND code_hash = ?2
        AND consumed_at IS NULL
        AND expires_at > ?3
      ORDER BY created_at DESC
      LIMIT 1`,
  ).bind(emailHash, codeHash, now).first();
  if (!challenge) return jsonResponse(request, env, { ok: false }, 400);

  if (payload.password !== undefined) {
    if (!validPassword(payload.password)) return jsonResponse(request, env, { ok: false }, 400);
    if (!passwordAuthConfigured(env)) return jsonResponse(request, env, { ok: false }, 503);
  }
  // Atomically claim the code: concurrent verification must never reuse it.
  const claimed = await env.DB.prepare(
    `UPDATE auth_login_codes SET consumed_at = ?2
      WHERE id = ?1 AND consumed_at IS NULL AND expires_at > ?2 RETURNING id`,
  ).bind(challenge.id, new Date().toISOString()).first();
  if (!claimed) return jsonResponse(request, env, { ok: false }, 400);
  const userId = `user-${crypto.randomUUID().replaceAll("-", "")}`;
  await env.DB.prepare(
    `INSERT INTO users (
       id, email_hash, email_ciphertext, email_iv, display_name,
       language, country, target_intake, created_at, updated_at
     ) VALUES (?1, ?2, ?3, ?4, NULL, ?5, NULL, NULL, ?6, ?6)
     ON CONFLICT(email_hash) DO UPDATE SET
       email_ciphertext = excluded.email_ciphertext,
       email_iv = excluded.email_iv,
       language = excluded.language,
       updated_at = excluded.updated_at`,
  ).bind(
    userId,
    emailHash,
    challenge.email_ciphertext,
    challenge.email_iv,
    challenge.language,
    now,
  ).run();
  const user = await env.DB.prepare(
    `SELECT u.*, p.credential_version FROM users u
       LEFT JOIN user_password_auth p ON p.user_id = u.id WHERE u.email_hash = ?1`,
  ).bind(emailHash).first();
  if (payload.password !== undefined) {
    const version = crypto.randomUUID();
    // Serialize remote writes and invalidate in-flight logins before the network call.
    const locked = await env.DB.prepare(`INSERT INTO user_password_auth
      (user_id, credential_version, ready, reset_started_at, updated_at)
      VALUES (?1, ?2, 0, ?3, ?3) ON CONFLICT(user_id) DO UPDATE SET
      credential_version = excluded.credential_version, ready = 0,
      reset_started_at = excluded.reset_started_at, updated_at = excluded.updated_at
      WHERE user_password_auth.reset_started_at IS NULL OR user_password_auth.reset_started_at < ?4
      RETURNING user_id`).bind(user.id, version, now, new Date(Date.now() - 120_000).toISOString()).first();
    if (!locked) return jsonResponse(request, env, { ok: false }, 409);
    await env.DB.batch([
      env.DB.prepare("DELETE FROM auth_sessions WHERE user_id = ?1").bind(user.id),
      env.DB.prepare("UPDATE auth_login_codes SET consumed_at = ?2 WHERE email_hash = ?1 AND consumed_at IS NULL").bind(emailHash, now),
    ]);
    try {
      await setPassword(env, user.id, email, payload.password);
    } catch {
      // Fail closed after an ambiguous write. A fresh verified reset repairs it.
      await env.DB.prepare(`UPDATE user_password_auth SET reset_started_at = NULL
        WHERE user_id = ?1 AND credential_version = ?2`).bind(user.id, version).run();
      return jsonResponse(request, env, { ok: false }, 503);
    }
    const completed = await env.DB.prepare(`UPDATE user_password_auth
      SET ready = 1, reset_started_at = NULL WHERE user_id = ?1 AND credential_version = ?2
      RETURNING user_id`).bind(user.id, version).first();
    if (!completed) return jsonResponse(request, env, { ok: false }, 409);
    user.credential_version = version;
  }
  return createSession(request, env, user);
}

async function createSession(request, env, user) {
  const now = new Date().toISOString();
  const token = randomToken(36);
  const created = await env.DB.prepare(
    `INSERT INTO auth_sessions (session_hash, user_id, created_at, expires_at)
     SELECT ?1, ?2, ?3, ?4 WHERE
       COALESCE((SELECT credential_version FROM user_password_auth WHERE user_id = ?2), '') = ?5
       AND NOT EXISTS (SELECT 1 FROM user_password_auth WHERE user_id = ?2 AND reset_started_at IS NOT NULL)
     RETURNING session_hash`,
  ).bind(
    await sha256Hex(token),
    user.id,
    now,
    new Date(Date.now() + AUTH_SESSION_TTL_MS).toISOString(),
    user.credential_version || "",
  ).first();
  if (!created) return jsonResponse(request, env, { ok: false }, 401);
  const favorites = await listUserFavoriteKeys(env, user.id);
  return jsonResponse(request, env, {
    ok: true,
    token,
    user: publicUser(user),
    favorites,
  });
}

async function loginWithPassword(request, env) {
  if (!allowedOrigin(request.headers.get("Origin"), env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  if (!authSecret(env)) return jsonResponse(request, env, { ok: false }, 503);
  let payload;
  let email;
  try {
    payload = await authPayload(request);
    email = normalizeEmail(payload.email);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  // Complexity applies when setting a password, not to existing credentials.
  if (typeof payload.password !== "string" || payload.password.length < 6 || new TextEncoder().encode(payload.password).length > 72) return jsonResponse(request, env, { ok: false }, 401);
  const emailHash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const ipHash = await hmacHex(authSecret(env), request.headers.get("CF-Connecting-IP") || "unknown");
  const allowed = await Promise.all([
    consumeRoadmapRateLimit(env, "password-email", emailHash, 10, 15 * 60_000),
    consumeRoadmapRateLimit(env, "password-ip", ipHash, 50, 15 * 60_000),
  ]);
  if (allowed.includes(false)) return jsonResponse(request, env, { ok: false }, 429);
  if (!(await verifyTurnstile(payload.turnstileToken, request, env, "auth-login"))) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  if (!passwordAuthConfigured(env)) return jsonResponse(request, env, { ok: false }, 503);
  const user = await env.DB.prepare(`SELECT u.*, p.credential_version, p.ready, p.reset_started_at FROM users u
    LEFT JOIN user_password_auth p ON p.user_id = u.id WHERE u.email_hash = ?1`).bind(emailHash).first();
  let verified;
  try {
    verified = await verifyPassword(env, user?.id, email, payload.password);
  } catch {
    return jsonResponse(request, env, { ok: false }, 503);
  }
  if (!verified || !user?.ready || user.reset_started_at) {
    return jsonResponse(request, env, { ok: false }, 401);
  }
  return createSession(request, env, user);
}

async function listUserFavoriteKeys(env, userId) {
  const rows = await env.DB.prepare(
    `SELECT item_key FROM user_favorites
      WHERE user_id = ?1
      ORDER BY created_at ASC`,
  ).bind(userId).all();
  return (rows.results || []).map((row) => row.item_key);
}

async function getMe(request, env) {
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  return jsonResponse(request, env, {
    user: publicUser(user),
    favorites: await listUserFavoriteKeys(env, user.id),
  });
}

async function updateMe(request, env) {
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let displayName;
  let country;
  let targetIntake;
  try {
    displayName = normalizeProfileText(payload.displayName, 60);
    country = normalizeProfileText(payload.country, 80);
    targetIntake = normalizeProfileText(payload.targetIntake, 80);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const language = normalizeLanguage(payload.language);
  await env.DB.prepare(
    `UPDATE users SET
       display_name = ?2,
       language = ?3,
       country = ?4,
       target_intake = ?5,
       updated_at = ?6
     WHERE id = ?1`,
  ).bind(
    user.id,
    displayName || null,
    language,
    country || null,
    targetIntake || null,
    new Date().toISOString(),
  ).run();
  const updated = await env.DB.prepare(
    `SELECT id, display_name, language, country, target_intake
       FROM users WHERE id = ?1`,
  ).bind(user.id).first();
  return jsonResponse(request, env, { ok: true, user: publicUser(updated) });
}

async function updateMyFavorites(request, env) {
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let favorites;
  try {
    if (!Array.isArray(payload?.favorites)) throw new Error("missing favorites");
    favorites = [...new Set(payload.favorites.map(normalizeFavoriteKey))];
    if (favorites.length > 500) throw new Error("too many favorites");
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const now = new Date().toISOString();
  const statements = [
    env.DB.prepare("DELETE FROM user_favorites WHERE user_id = ?1").bind(user.id),
    ...favorites.map((itemKey) =>
      env.DB.prepare(
        `INSERT INTO user_favorites (user_id, item_key, created_at)
         VALUES (?1, ?2, ?3)`,
      ).bind(user.id, itemKey, now),
    ),
  ];
  await env.DB.batch(statements);
  return jsonResponse(request, env, { ok: true, favorites });
}

const APPLICATION_STAGES = new Set([
  "unmarked", "preparing", "submitted", "waiting", "admitted", "rejected", "withdrawn",
]);

const APPLICATION_MATERIALS = new Set([
  "transcript", "degree", "language", "test", "references", "statement", "cv", "portfolio",
]);

function normalizeRoundKey(value) {
  if (typeof value !== "string" || !value.startsWith("window:")) throw new Error("invalid round");
  return normalizeFavoriteKey(value);
}

// A reset must succeed on an unmarked favourite, but leave dormant data
// untouched if the user has since removed that favourite. D1 batches are atomic.
async function resetRoundMark(env, userId, itemKey, material = null) {
  const membership = "SELECT 1 FROM user_favorites WHERE user_id = ?1 AND item_key = ?2";
  const deletion = material === null
    ? env.DB.prepare(
        `DELETE FROM user_application_progress WHERE user_id = ?1 AND item_key = ?2
           AND EXISTS (${membership})`,
      ).bind(userId, itemKey)
    : env.DB.prepare(
        `DELETE FROM user_application_materials WHERE user_id = ?1 AND item_key = ?2 AND material = ?3
           AND EXISTS (${membership})`,
      ).bind(userId, itemKey, material);
  const [check] = await env.DB.batch([env.DB.prepare(membership).bind(userId, itemKey), deletion]);
  return check.results.length > 0;
}

async function applicationProgress(request, env) {
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  if (request.method === "GET") {
    // Favourite sync replaces the list. Retain progress through replacements,
    // but only show and apply it while this exact round is saved.
    const rows = await env.DB.prepare(
      `SELECT p.item_key AS itemKey, p.stage
         FROM user_favorites f
         JOIN user_application_progress p ON p.user_id = f.user_id AND p.item_key = f.item_key
        WHERE f.user_id = ?1 ORDER BY f.item_key`,
    ).bind(user.id).all();
    return jsonResponse(request, env, { ok: true, progress: rows.results });
  }
  const body = await authPayload(request).catch(() => null);
  const stage = body?.stage;
  let itemKey;
  try {
    if (!APPLICATION_STAGES.has(stage)) throw new Error("invalid progress");
    itemKey = normalizeRoundKey(body.itemKey);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }

  let saved;
  if (stage === "unmarked") {
    saved = await resetRoundMark(env, user.id, itemKey);
  } else {
    saved = await env.DB.prepare(
      `INSERT INTO user_application_progress (user_id, item_key, stage, updated_at)
       SELECT user_id, item_key, ?3, ?4 FROM user_favorites WHERE user_id = ?1 AND item_key = ?2
       ON CONFLICT(user_id, item_key) DO UPDATE SET stage = excluded.stage, updated_at = excluded.updated_at
       RETURNING item_key`,
    ).bind(user.id, itemKey, stage, new Date().toISOString()).first();
  }
  if (!saved) return jsonResponse(request, env, { ok: false }, 409);
  return jsonResponse(request, env, { ok: true, itemKey, stage });
}

async function applicationMaterials(request, env) {
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  if (request.method === "GET") {
    const { results } = await env.DB.prepare(
      `SELECT f.item_key AS itemKey, json_group_object(m.material, m.status) AS items
         FROM user_favorites f
         JOIN user_application_materials m ON m.user_id = f.user_id AND m.item_key = f.item_key
        WHERE f.user_id = ?1 GROUP BY f.item_key ORDER BY f.item_key`,
    ).bind(user.id).all();
    const materials = results.map(({ itemKey, items }) => ({ itemKey, items: JSON.parse(items) }));
    return jsonResponse(request, env, { ok: true, materials });
  }

  // Only fixed checklist labels and marks are accepted. No documents or notes.
  const body = await authPayload(request).catch(() => null);
  const { material, status } = body || {};
  let itemKey;
  try {
    itemKey = normalizeRoundKey(body?.itemKey);
    if (itemKey !== body.itemKey || Object.keys(body).length !== 3 ||
        !APPLICATION_MATERIALS.has(material) || !["pending", "ready", "skip"].includes(status)) {
      throw new Error("invalid material");
    }
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }

  let saved;
  if (status === "pending") {
    saved = await resetRoundMark(env, user.id, itemKey, material);
  } else {
    saved = await env.DB.prepare(
      `INSERT INTO user_application_materials (user_id, item_key, material, status, updated_at)
       SELECT user_id, item_key, ?3, ?4, ?5 FROM user_favorites WHERE user_id = ?1 AND item_key = ?2
       ON CONFLICT(user_id, item_key, material) DO UPDATE SET status = excluded.status, updated_at = excluded.updated_at
       RETURNING item_key`,
    ).bind(user.id, itemKey, material, status, new Date().toISOString()).first();
  }
  if (!saved) return jsonResponse(request, env, { ok: false }, 409);
  return jsonResponse(request, env, { ok: true, itemKey, material, status });
}

async function logout(request, env) {
  const header = request.headers.get("Authorization") || "";
  const match = header.match(/^Bearer\s+(.+)$/i);
  if (match) {
    await env.DB.prepare(
      "DELETE FROM auth_sessions WHERE session_hash = ?1",
    ).bind(await sha256Hex(match[1])).run();
  }
  return jsonResponse(request, env, { ok: true });
}

function universityComment(row) {
  const anonymous = row.author === "good people";
  return {
    id: row.id,
    universityId: row.university_id,
    author: row.author,
    anonymous,
    body: row.body,
    createdAt: row.created_at,
  };
}

async function listUniversityComments(request, env, universityId) {
  let normalizedUniversityId;
  try {
    normalizedUniversityId = normalizeUniversityId(universityId);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const rows = await env.DB.prepare(
    `SELECT id, university_id, author, body, created_at
       FROM university_comments
      WHERE university_id = ?1 AND hidden_at IS NULL
      ORDER BY created_at DESC
      LIMIT 80`,
  ).bind(normalizedUniversityId).all();
  return jsonResponse(request, env, {
    comments: (rows.results || []).map(universityComment),
  });
}

async function createUniversityComment(request, env, universityId) {
  if (!allowedOrigin(request.headers.get("Origin"), env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  const user = await requireUser(request, env);
  if (!user) return jsonResponse(request, env, { ok: false }, 401);
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let normalizedUniversityId;
  let author;
  let body;
  try {
    normalizedUniversityId = normalizeUniversityId(universityId);
    author = payload.anonymous === true
      ? "good people"
      : normalizeCommentText(user.display_name || "", 40, false) ||
        "GradWindow user";
    body = normalizeCommentText(payload.body, 800);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const identity = {
    visitorHash: user.id,
    ipHash: "",
  };
  if (env.ROADMAP_VOTER_HASH_KEY) {
    const ip = request.headers.get("CF-Connecting-IP") || "";
    identity.ipHash = ip ? await hmacHex(env.ROADMAP_VOTER_HASH_KEY, ip) : "";
  }
  const [visitorAllowed, ipAllowed] = await Promise.all([
    consumeRoadmapRateLimit(env, "comment-visitor", identity.visitorHash, 8, 60 * 60_000),
    identity.ipHash
      ? consumeRoadmapRateLimit(env, "comment-ip", identity.ipHash, 40, 60 * 60_000)
      : true,
  ]);
  if (!visitorAllowed || !ipAllowed) {
    return jsonResponse(request, env, { ok: false }, 429);
  }
  const id = `comment-${crypto.randomUUID().replaceAll("-", "")}`;
  const now = new Date().toISOString();
  await env.DB.prepare(
    `INSERT INTO university_comments (
       id, university_id, visitor_hash, author, body, created_at, hidden_at
     ) VALUES (?1, ?2, ?3, ?4, ?5, ?6, NULL)`,
  ).bind(id, normalizedUniversityId, identity.visitorHash, author, body, now).run();
  return jsonResponse(request, env, {
    ok: true,
    comment: universityComment({
      id,
      university_id: normalizedUniversityId,
      author,
      body,
      created_at: now,
    }),
  });
}

async function sendEmail(env, { to, subject, html, text, headers = {}, idempotencyKey }) {
  const response = await fetch("https://api.resend.com/emails", {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.RESEND_API_KEY}`,
      "Content-Type": "application/json",
      ...(idempotencyKey ? { "Idempotency-Key": idempotencyKey } : {}),
    },
    body: JSON.stringify({
      from: env.RESEND_FROM,
      to: [to],
      subject,
      html,
      text,
      headers,
    }),
  });
  if (!response.ok) throw new Error(`email provider returned ${response.status}`);
}

function confirmationEmail(language, confirmationUrl) {
  if (language === "zh") {
    return {
      subject: "确认订阅 GradWindow 申请开放提醒",
      text: `请点击以下链接确认订阅：${confirmationUrl}\n\n如果不是你提交的邮箱，请忽略本邮件。`,
      html: `<p>请点击下方链接确认订阅 GradWindow 申请开放提醒：</p>
        <p><a href="${escapeHtml(confirmationUrl)}">确认订阅</a></p>
        <p>如果不是你提交的邮箱，请忽略本邮件。</p>`,
    };
  }
  return {
    subject: "Confirm your GradWindow application alerts",
    text: `Confirm your subscription: ${confirmationUrl}\n\nIf you did not request this, ignore this email.`,
    html: `<p>Confirm your GradWindow application-opening alerts:</p>
      <p><a href="${escapeHtml(confirmationUrl)}">Confirm subscription</a></p>
      <p>If you did not request this, ignore this email.</p>`,
  };
}

async function subscribe(request, env) {
  const origin = request.headers.get("Origin");
  if (!allowedOrigin(origin, env.ALLOWED_ORIGINS)) {
    return jsonResponse(request, env, { ok: false }, 403);
  }
  let payload;
  try {
    payload = await request.json();
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  if (payload.consent !== true) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  if (
    !(await verifyTurnstile(
      payload.turnstileToken,
      request,
      env,
      "turnstile-spin-v1",
    ))
  ) {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  let email;
  try {
    email = normalizeEmail(payload.email);
  } catch {
    return jsonResponse(request, env, { ok: false }, 400);
  }
  const language = normalizeLanguage(payload.language);
  const emailHash = await hmacHex(env.EMAIL_INDEX_KEY, email);
  const existing = await env.DB.prepare(
    `SELECT status, confirmation_expires_at
     FROM subscribers WHERE email_hash = ?1`,
  ).bind(emailHash).first();
  if (existing?.status === "active") {
    return jsonResponse(request, env, { ok: true });
  }
  const resendCutoff = new Date(Date.now() + 23 * 60 * 60 * 1000);
  if (
    existing?.status === "pending" &&
    existing.confirmation_expires_at &&
    new Date(existing.confirmation_expires_at) > resendCutoff
  ) {
    return jsonResponse(request, env, { ok: true });
  }

  const encrypted = await encryptEmail(email, env.EMAIL_ENCRYPTION_KEY);
  const confirmationToken = randomToken();
  const tokenHash = await sha256Hex(confirmationToken);
  const now = new Date();
  const expires = new Date(now.getTime() + 24 * 60 * 60 * 1000);
  await env.DB.prepare(
    `INSERT INTO subscribers (
       email_hash, email_ciphertext, email_iv, language, status,
       confirmation_token_hash, confirmation_expires_at, created_at,
       confirmed_at, unsubscribed_at
     ) VALUES (?1, ?2, ?3, ?4, 'pending', ?5, ?6, ?7, NULL, NULL)
     ON CONFLICT(email_hash) DO UPDATE SET
       email_ciphertext = excluded.email_ciphertext,
       email_iv = excluded.email_iv,
       language = excluded.language,
       status = 'pending',
       confirmation_token_hash = excluded.confirmation_token_hash,
       confirmation_expires_at = excluded.confirmation_expires_at,
       unsubscribed_at = NULL`,
  ).bind(
    emailHash,
    encrypted.ciphertext,
    encrypted.iv,
    language,
    tokenHash,
    expires.toISOString(),
    now.toISOString(),
  ).run();

  const confirmationUrl =
    `${env.API_BASE_URL.replace(/\/$/, "")}/confirm?token=` +
    encodeURIComponent(confirmationToken);
  await sendEmail(env, {
    to: email,
    ...confirmationEmail(language, confirmationUrl),
  });
  return jsonResponse(request, env, { ok: true });
}

async function confirm(request, env, url) {
  const token = url.searchParams.get("token") || "";
  const tokenHash = await sha256Hex(token);
  const subscriber = await env.DB.prepare(
    `SELECT email_hash FROM subscribers
     WHERE status = 'pending'
       AND confirmation_token_hash = ?1
       AND confirmation_expires_at > ?2`,
  ).bind(tokenHash, new Date().toISOString()).first();
  if (!subscriber) {
    return Response.redirect(
      `${env.PUBLIC_SITE_URL}/?subscription=invalid#subscribe`,
      302,
    );
  }
  await env.DB.prepare(
    `UPDATE subscribers SET
       status = 'active',
       confirmed_at = ?2,
       confirmation_token_hash = NULL,
       confirmation_expires_at = NULL
     WHERE email_hash = ?1`,
  ).bind(subscriber.email_hash, new Date().toISOString()).run();
  return Response.redirect(
    `${env.PUBLIC_SITE_URL}/?subscription=confirmed#subscribe`,
    302,
  );
}

async function unsubscribe(env, url) {
  const emailHash = await verifyUnsubscribeToken(
    url.searchParams.get("token"),
    env.TOKEN_SIGNING_KEY,
  );
  if (emailHash) {
    await env.DB.prepare(
      `UPDATE subscribers SET
         status = 'unsubscribed',
         email_ciphertext = NULL,
         email_iv = NULL,
         confirmation_token_hash = NULL,
         confirmation_expires_at = NULL,
         unsubscribed_at = ?2
       WHERE email_hash = ?1`,
    ).bind(emailHash, new Date().toISOString()).run();
  }
  return new Response(
    `<!doctype html>
    <html lang="en">
    <head>
      <meta charset="utf-8">
      <meta name="viewport" content="width=device-width, initial-scale=1">
      <meta name="referrer" content="no-referrer">
      <meta name="robots" content="noindex">
      <title>Unsubscribed / 已退订 · GradWindow</title>
      <style>
        :root { color-scheme: light dark; --paper: #faf9f5; --ink: #222628; --accent: #304e71; --line: #d5d8d7; }
        @media (prefers-color-scheme: dark) {
          :root { --paper: #121828; --ink: #f4f1e9; --accent: #a9bffd; --line: #394255; }
        }
        body { margin: auto; max-width: 40rem; background: var(--paper); color: var(--ink);
          padding: 1rem; font: 400 .875rem/1.57 system-ui, "PingFang SC", "Microsoft YaHei", sans-serif; overflow-wrap: anywhere; }
        header { display: flex; align-items: center; gap: 9px; padding-bottom: 1rem; border-bottom: 1px solid var(--line);
          font: 600 min(1.5rem, 9vw)/1.2 Georgia, serif; }
        svg { width: 26px; height: 30px; flex: none; color: var(--accent); }
        h1 { font-size: 1.5rem; font-weight: 600; line-height: 1.3334; margin: 2rem 0 1rem; }
        p { margin: .5rem 0; }
        a { display: inline-block; padding-block: .75rem; color: var(--accent); text-underline-offset: 3px; }
      </style>
    </head>
    <body>
      <header>
        <svg viewBox="0 0 36 38" fill="currentColor" aria-hidden="true">
          <path d="M2 36V17a16 16 0 0 1 32 0v19H2Z"/>
          <path d="M6 31V17a12 12 0 0 1 24 0v14Z" fill="var(--paper)"/>
          <circle cx="24" cy="16" r="4.5"/>
          <path d="M5 31v-6l11-8v14h4v-6l11-5v11Z"/>
          <path d="M18 4v29" stroke="currentColor" stroke-width="3"/>
        </svg>
        GradWindow
      </header>
      <main>
        <h1>Unsubscribed / <span lang="zh-CN">已退订</span></h1>
        <p>You will no longer receive GradWindow alerts.</p>
        <p lang="zh-CN">你将不再收到 GradWindow 邮件提醒。</p>
        <a href="${escapeHtml(env.PUBLIC_SITE_URL)}">Return to GradWindow / <span lang="zh-CN">返回看板</span></a>
      </main>
    </body>
    </html>`,
    { headers: { "Content-Type": "text/html; charset=utf-8" } },
  );
}

function chunks(items, size) {
  const result = [];
  for (let index = 0; index < items.length; index += size) {
    result.push(items.slice(index, index + size));
  }
  return result;
}

function placeholders(count) {
  return Array.from({ length: count }, () => "?").join(", ");
}

function groupedDigestItems(language, events) {
  const groups = new Map();
  for (const event of events) {
    const school = language === "zh" && event.schoolZh
      ? event.schoolZh
      : event.school;
    const key = `${school}\u0000${event.closesAt}`;
    const current = groups.get(key) || {
      school,
      closesAt: event.closesAt,
      count: 0,
    };
    current.count += 1;
    groups.set(key, current);
  }
  return [...groups.values()].sort(
    (left, right) =>
      right.count - left.count ||
      left.school.localeCompare(right.school) ||
      left.closesAt.localeCompare(right.closesAt),
  );
}

function digestEmail(language, events, unsubscribeUrl, siteUrl) {
  const groups = groupedDigestItems(language, events);
  const visibleGroups = groups.slice(0, MAX_DIGEST_GROUPS);
  const schoolCount = new Set(events.map((event) => event.school)).size;
  const deadlineCount = new Set(events.map((event) => event.closesAt)).size;
  const subject = language === "zh"
    ? `GradWindow：${schoolCount} 所学校的申请窗口更新`
    : `GradWindow digest: updates from ${schoolCount} ${
        schoolCount === 1 ? "university" : "universities"
      }`;
  const intro = language === "zh"
    ? `本次官网核验发现申请窗口更新，涉及 ${schoolCount} 所学校和 ${deadlineCount} 个截止日期。相同学校和截止日期已合并。`
    : `This official-source check found application-window updates across ${schoolCount} universities and ${deadlineCount} deadlines. Matching universities and deadlines are grouped.`;
  const textItems = visibleGroups.map((group) =>
    language === "zh"
      ? `${group.school}：${group.count} 个项目，截止日期 ${group.closesAt}`
      : `${group.school}: ${group.count} programmes, deadline ${group.closesAt}`,
  );
  const remaining = groups.length - visibleGroups.length;
  if (remaining > 0) {
    textItems.push(
      language === "zh"
        ? `另有 ${remaining} 组更新，请在网站查看完整清单。`
        : `${remaining} more grouped updates are available on the website.`,
    );
  }
  const callToAction = language === "zh"
    ? `查看完整申请窗口：${siteUrl}`
    : `View all application windows: ${siteUrl}`;
  const htmlItems = visibleGroups.map((group) => {
    const line = language === "zh"
      ? `${group.school}：${group.count} 个项目，截止日期 ${group.closesAt}`
      : `${group.school}: ${group.count} programmes, deadline ${group.closesAt}`;
    return `<li>${escapeHtml(line)}</li>`;
  }).join("");
  const remainingHtml = remaining > 0
    ? `<p>${escapeHtml(
        language === "zh"
          ? `另有 ${remaining} 组更新，请在网站查看完整清单。`
          : `${remaining} more grouped updates are available on the website.`,
      )}</p>`
    : "";
  return {
    subject,
    text: `${intro}\n\n${textItems.join("\n")}\n\n${callToAction}\n\nUnsubscribe: ${unsubscribeUrl}`,
    html: `<p>${escapeHtml(intro)}</p>
      <ul>${htmlItems}</ul>
      ${remainingHtml}
      <p><a href="${escapeHtml(siteUrl)}">View all application windows / 查看完整申请窗口</a></p>
      <hr><p style="font-size:12px"><a href="${escapeHtml(unsubscribeUrl)}">Unsubscribe / 退订</a></p>`,
  };
}

function validEvent(event) {
  return (
    event &&
    typeof event.id === "string" &&
    typeof event.school === "string" &&
    typeof event.program === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(event.opensAt || "") &&
    /^\d{4}-\d{2}-\d{2}$/.test(event.closesAt || "") &&
    /^https:\/\//.test(event.applicationUrl || "") &&
    /^https:\/\//.test(event.sourceUrl || "")
  );
}

async function storeNotificationEvents(env, eventByKey, discoveredAt) {
  for (const batch of chunks([...eventByKey.entries()], MAX_SQL_VALUES / 3)) {
    const values = batch.flatMap(([eventKey, event]) => [
      eventKey,
      JSON.stringify(event),
      discoveredAt,
    ]);
    const rows = batch.map(() => "(?, ?, ?)").join(", ");
    await env.DB.prepare(
      `INSERT OR IGNORE INTO notification_events
       (event_key, payload_json, discovered_at) VALUES ${rows}`,
    ).bind(...values).run();
  }
}

async function notificationDiscoveryTimes(env, eventKeys) {
  const discoveredByKey = new Map();
  for (const batch of chunks(eventKeys, MAX_SQL_VALUES)) {
    const result = await env.DB.prepare(
      `SELECT event_key, discovered_at FROM notification_events
       WHERE event_key IN (${placeholders(batch.length)})`,
    ).bind(...batch).all();
    for (const row of result.results || []) {
      discoveredByKey.set(row.event_key, row.discovered_at);
    }
  }
  return discoveredByKey;
}

async function pendingSubscribers(env, eventKeys) {
  const subscribers = new Map();
  for (const batch of chunks(eventKeys, MAX_SQL_VALUES - 1)) {
    if (subscribers.size >= MAX_SENDS_PER_REQUEST) break;
    const result = await env.DB.prepare(
      `SELECT DISTINCT s.email_hash, s.email_ciphertext, s.email_iv,
         s.language, s.confirmed_at
       FROM subscribers s
       JOIN notification_events e
         ON e.event_key IN (${placeholders(batch.length)})
       LEFT JOIN deliveries d
         ON d.email_hash = s.email_hash AND d.event_key = e.event_key
       WHERE s.status = 'active'
         AND s.confirmed_at <= e.discovered_at
         AND d.event_key IS NULL
       LIMIT ?`,
    ).bind(
      ...batch,
      MAX_SENDS_PER_REQUEST - subscribers.size,
    ).all();
    for (const subscriber of result.results || []) {
      subscribers.set(subscriber.email_hash, subscriber);
    }
  }
  return [...subscribers.values()];
}

async function deliveredEventKeys(env, emailHash, eventKeys) {
  const delivered = new Set();
  for (const batch of chunks(eventKeys, MAX_SQL_VALUES - 1)) {
    const result = await env.DB.prepare(
      `SELECT event_key FROM deliveries
       WHERE email_hash = ?
         AND event_key IN (${placeholders(batch.length)})`,
    ).bind(emailHash, ...batch).all();
    for (const row of result.results || []) {
      delivered.add(row.event_key);
    }
  }
  return delivered;
}

async function recordDigestDeliveries(env, eventKeys, emailHash, sentAt) {
  for (const batch of chunks(eventKeys, MAX_SQL_VALUES - 2)) {
    await env.DB.prepare(
      `INSERT OR IGNORE INTO deliveries (event_key, email_hash, sent_at)
       SELECT event_key, ?, ? FROM notification_events
       WHERE event_key IN (${placeholders(batch.length)})`,
    ).bind(emailHash, sentAt, ...batch).run();
  }
}

async function notify(request, env, deadlines = false) {
  const adminApiKey = String(env.ADMIN_API_KEY || "").trim();
  if (
    !adminApiKey ||
    !(await secretsEqual(
      request.headers.get("Authorization"),
      `Bearer ${adminApiKey}`,
    ))
  ) {
    return jsonResponse(request, env, { ok: false }, 401);
  }
  const payload = await request.json().catch(() => null);
  if (deadlines) {
    const result = await deliverDeadlineReminders(env, payload, sendEmail);
    return result
      ? jsonResponse(request, env, { ok: true, ...result })
      : jsonResponse(request, env, { ok: false }, 400);
  }
  const events = Array.isArray(payload?.events) ? payload.events : [];
  // A deadline batch accidentally routed here must never reach the sitewide list.
  if (payload?.day !== undefined || !events.length || events.length > MAX_EVENTS ||
      !events.every(validEvent)) {
    return jsonResponse(request, env, { ok: false }, 400);
  }

  const discoveredAt = new Date().toISOString();
  const eventByKey = new Map(
    events.map((event) => [`${event.id}:${event.opensAt}`, event]),
  );
  const eventKeys = [...eventByKey.keys()];
  await storeNotificationEvents(env, eventByKey, discoveredAt);
  const discoveredByKey = await notificationDiscoveryTimes(env, eventKeys);
  const subscribers = await pendingSubscribers(env, eventKeys);

  let sent = 0;
  let failed = 0;
  for (const subscriber of subscribers) {
    try {
      const delivered = await deliveredEventKeys(
        env,
        subscriber.email_hash,
        eventKeys,
      );
      const pendingEntries = [...eventByKey.entries()].filter(
        ([eventKey]) =>
          !delivered.has(eventKey) &&
          subscriber.confirmed_at <= discoveredByKey.get(eventKey),
      );
      if (!pendingEntries.length) continue;
      const email = await decryptEmail(
        subscriber.email_ciphertext,
        subscriber.email_iv,
        env.EMAIL_ENCRYPTION_KEY,
      );
      const unsubscribeToken = await signedUnsubscribeToken(
        subscriber.email_hash,
        env.TOKEN_SIGNING_KEY,
      );
      const unsubscribeUrl =
        `${env.API_BASE_URL.replace(/\/$/, "")}/unsubscribe?token=` +
        encodeURIComponent(unsubscribeToken);
      await sendEmail(env, {
        to: email,
        headers: {
          "List-Unsubscribe": `<${unsubscribeUrl}>`,
          "List-Unsubscribe-Post": "List-Unsubscribe=One-Click",
        },
        ...digestEmail(
          subscriber.language,
          pendingEntries.map(([, event]) => event),
          unsubscribeUrl,
          env.PUBLIC_SITE_URL,
        ),
      });
      await recordDigestDeliveries(
        env,
        pendingEntries.map(([eventKey]) => eventKey),
        subscriber.email_hash,
        new Date().toISOString(),
      );
      sent += 1;
    } catch {
      failed += 1;
    }
  }
  return jsonResponse(request, env, { ok: true, sent, failed });
}

async function cleanup(env) {
  const now = new Date();
  const stalePending = new Date(now.getTime() - 7 * 86400_000).toISOString();
  const staleUnsubscribed = new Date(now.getTime() - 30 * 86400_000).toISOString();
  await env.DB.batch([
    env.DB.prepare(
      `DELETE FROM auth_login_codes
       WHERE expires_at < ?1 OR consumed_at < ?1`,
    ).bind(stalePending),
    env.DB.prepare(
      `DELETE FROM auth_sessions
       WHERE expires_at < ?1`,
    ).bind(now.toISOString()),
    env.DB.prepare(
      `DELETE FROM subscribers
       WHERE status = 'pending' AND created_at < ?1`,
    ).bind(stalePending),
    env.DB.prepare(
      `DELETE FROM subscribers
       WHERE status = 'unsubscribed' AND unsubscribed_at < ?1`,
    ).bind(staleUnsubscribed),
  ]);
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const universityCommentsMatch = url.pathname.match(
      /^\/universities\/([^/]+)\/comments$/,
    );
    if (request.method === "OPTIONS") {
      return new Response(null, {
        status: 204,
        headers: corsHeaders(request, env),
      });
    }
    if (request.method === "GET" && url.pathname === "/health") {
      return new Response("ok");
    }
    if (request.method === "POST" && url.pathname === "/auth/request") {
      return requestAuthCode(request, env);
    }
    if (request.method === "POST" && url.pathname === "/auth/login") {
      return loginWithPassword(request, env);
    }
    if (request.method === "POST" && url.pathname === "/auth/verify") {
      return verifyAuthCode(request, env);
    }
    if (request.method === "POST" && url.pathname === "/auth/logout") {
      return logout(request, env);
    }
    if (request.method === "GET" && url.pathname === "/me") {
      return getMe(request, env);
    }
    if (request.method === "PATCH" && url.pathname === "/me") {
      return updateMe(request, env);
    }
    if (request.method === "PUT" && url.pathname === "/me/favorites") {
      return updateMyFavorites(request, env);
    }
    if (["GET", "PUT"].includes(request.method) && url.pathname === "/me/application-progress") {
      return applicationProgress(request, env);
    }
    if (["GET", "PUT"].includes(request.method) && url.pathname === "/me/application-materials") {
      return applicationMaterials(request, env);
    }
    if (["GET", "PUT"].includes(request.method) && url.pathname === "/me/deadline-reminders") {
      const user = await requireUser(request, env);
      if (!user) return jsonResponse(request, env, { ok: false }, 401);
      const body = request.method === "PUT" ? await authPayload(request).catch(() => null) : undefined;
      const preference = await deadlinePreference(env, user, body);
      return preference
        ? jsonResponse(request, env, { ok: true, ...preference })
        : jsonResponse(request, env, { ok: false }, 400);
    }
    if (request.method === "GET" && url.pathname === "/roadmap") {
      return listRoadmap(request, env);
    }
    if (request.method === "GET" && url.pathname === "/admin/roadmap/stats") {
      return roadmapAdminStats(request, env);
    }
    if (request.method === "POST" && url.pathname === "/roadmap/votes") {
      return voteForRoadmapProposal(request, env);
    }
    if (request.method === "POST" && url.pathname === "/roadmap/proposals") {
      return createRoadmapProposal(request, env);
    }
    if (universityCommentsMatch && request.method === "GET") {
      return listUniversityComments(
        request,
        env,
        decodeURIComponent(universityCommentsMatch[1]),
      );
    }
    if (universityCommentsMatch && request.method === "POST") {
      return createUniversityComment(
        request,
        env,
        decodeURIComponent(universityCommentsMatch[1]),
      );
    }
    if (request.method === "POST" && url.pathname === "/subscribe") {
      return subscribe(request, env);
    }
    if (request.method === "GET" && url.pathname === "/confirm") {
      return confirm(request, env, url);
    }
    if (
      ["GET", "POST"].includes(request.method) &&
      url.pathname === "/unsubscribe"
    ) {
      return unsubscribe(env, url);
    }
    if (request.method === "POST" && url.pathname === "/admin/notify") {
      return notify(request, env);
    }
    if (request.method === "POST" && url.pathname === "/admin/deadline-reminders") {
      return notify(request, env, true);
    }
    if (["GET", "POST"].includes(request.method) && url.pathname === "/unsubscribe-deadlines") {
      return unsubscribeDeadlines(env, url, request.method);
    }
    return new Response("Not found", { status: 404 });
  },
  async scheduled(_controller, env) {
    await cleanup(env);
  },
};
