// GoldBT: saytdakı "Yeni analiz et" düyməsi.
// POST {code, pair}: kod düzdürsə, GitHub-da analiz workflow-unu (workflow_dispatch) həmin alət üçün başladır.
// GET: son analiz işinin vəziyyəti (gedir / bitdi, hansı alət), kod tələb etmir.
// GitHub tokeni (GH_DISPATCH_TOKEN) və düymə kodu (ANALYZE_CODE) yalnız serverdədir, brauzerə düşmür.
// Qoruma: kod, eyni anda bir iş, işlər arası 5 dəqiqə, gündə ən çox DAILY_LIMIT iş.

import { BAD_CODE_DELAY_MS, locked, noteFail, sameCode, sleep } from "./_code.js";

const GH = "https://api.github.com";
const WORKFLOW = "analyze.yml";
const COOLDOWN_S = 5 * 60;
const DAILY_LIMIT = 25;          // 25 analiz × ~5 Twelve Data sorğusu: api/live ehtiyatına sığır
const ACTIVE = new Set(["queued", "in_progress", "waiting", "requested", "pending"]);
// Analiz olunan alətlər (config.PAIRS ilə eyni). Başqa dəyər GitHub-a ötürülmür.
export const PAIRS = ["xauusd"];
const DEFAULT_PAIR = PAIRS[0];

function json(status, body, cdnSeconds = 0) {
  const headers = { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" };
  if (cdnSeconds) {
    headers["Cache-Control"] = "public, max-age=0, must-revalidate";
    headers["Vercel-CDN-Cache-Control"] = `max-age=${cdnSeconds}`;
  }
  return new Response(JSON.stringify(body), { status, headers });
}

async function gh(path, token, init = {}) {
  const r = await fetch(GH + path, {
    ...init,
    headers: {
      Accept: "application/vnd.github+json",
      Authorization: `Bearer ${token}`,
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "goldbt-site",
      ...(init.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!r.ok) {
    let detail = "";
    try { detail = String((await r.json()).message || "").slice(0, 200); } catch { /* JSON deyil */ }
    const err = new Error(`GitHub ${r.status}`);
    err.status = r.status;
    err.detail = detail;
    throw err;
  }
  return r.status === 204 ? null : r.json();
}

async function recentRuns(cfg) {
  const d = await gh(`/repos/${cfg.repo}/actions/workflows/${WORKFLOW}/runs?per_page=30`, cfg.token);
  return (d && d.workflow_runs) || [];
}

// GitHub işləri ən yenidən köhnəyə doğru qaytarır.
function summarize(runs, now) {
  const today = now.toISOString().slice(0, 10);
  return {
    last: runs[0] || null,
    active: runs.find((r) => ACTIVE.has(r.status)) || null,
    today: runs.filter((r) => r.event === "workflow_dispatch" && String(r.created_at).startsWith(today)).length,
  };
}

// İşin adı (run-name) "Analiz <alət>" şəklindədir; köhnə işlərdə alət yoxdur (qızıl idi).
const PAIR_RE = new RegExp(`\\b(${PAIRS.join("|")})\\b`, "i");
export function runPair(r) {
  const m = PAIR_RE.exec(String((r && r.display_title) || ""));
  return m ? m[1].toLowerCase() : DEFAULT_PAIR;
}

const brief = (r) => r && {
  status: r.status, conclusion: r.conclusion, created: r.created_at, updated: r.updated_at, pair: runPair(r),
};

function config() {
  const cfg = {
    token: process.env.GH_DISPATCH_TOKEN || "",
    repo: process.env.GH_REPO || "",
    ref: process.env.GH_REF || "",
    code: (process.env.ANALYZE_CODE || "").trim(),
  };
  cfg.ok = Boolean(cfg.token && cfg.repo && cfg.ref && cfg.code);
  return cfg;
}

const tokenProblem = (err) => [401, 403, 404].includes(err.status);

// Xəta cavabı: səbəb + GitHub-ın status kodu və mesajı (tokenin özü heç vaxt yazılmır).
function failure(err, where) {
  const status = Number(err.status) || 0;
  console.error(`api/analyze ${where}: GitHub ${status || "?"} ${err.detail || err.message || ""}`.trim());
  return { ok: false, reason: tokenProblem(err) ? "token" : "github", gh_status: status, gh_message: err.detail || "" };
}

async function status(cfg, now) {
  if (!cfg.ok) return json(200, { ok: true, configured: false }, 60);
  try {
    const s = summarize(await recentRuns(cfg), now);
    return json(200, { ok: true, configured: true, running: Boolean(s.active), run: brief(s.active || s.last) }, 10);
  } catch (err) {
    return json(200, { ...failure(err, "status"), configured: true }, 10);
  }
}

async function start(request, cfg, now) {
  if (!cfg.ok) return json(503, { ok: false, reason: "not_configured" });
  let body = {};
  try { body = await request.json(); } catch { /* boş və ya JSON olmayan gövdə */ }
  const code = body && typeof body.code === "string" ? body.code.trim() : "";
  const pair = body && body.pair !== undefined ? body.pair : DEFAULT_PAIR;
  if (!PAIRS.includes(pair)) return json(400, { ok: false, reason: "bad_pair" });
  if (locked()) return json(429, { ok: false, reason: "locked" });
  if (!code || !sameCode(code, cfg.code)) {
    noteFail();
    await sleep(BAD_CODE_DELAY_MS);
    return json(401, { ok: false, reason: "bad_code" });
  }
  try {
    const s = summarize(await recentRuns(cfg), now);
    if (s.active) return json(409, { ok: false, reason: "running", started: s.active.created_at, pair: runPair(s.active) });
    const age = s.last ? (now.getTime() - Date.parse(s.last.created_at)) / 1000 : Infinity;
    if (age < COOLDOWN_S) return json(429, { ok: false, reason: "cooldown", retry_after: Math.ceil(COOLDOWN_S - age) });
    if (s.today >= DAILY_LIMIT) return json(429, { ok: false, reason: "daily_limit", limit: DAILY_LIMIT });
    await gh(`/repos/${cfg.repo}/actions/workflows/${WORKFLOW}/dispatches`, cfg.token, {
      method: "POST",
      body: JSON.stringify({ ref: cfg.ref, inputs: { mode: "full", pair } }),
    });
    return json(202, { ok: true, started: now.toISOString(), pair });
  } catch (err) {
    return json(502, failure(err, "dispatch"));
  }
}

export default {
  async fetch(request) {
    const cfg = config();
    const now = new Date();
    if (request.method === "GET") return status(cfg, now);
    if (request.method === "POST") return start(request, cfg, now);
    return json(405, { ok: false, reason: "method" });
  },
};
