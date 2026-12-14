// api/analyze.js: kod yoxlaması, qoruma qaydaları və GitHub-a gedən sorğu.
// İşə salmaq: node --test tests/js/
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

const { default: handler } = await import("../../src/goldbt/site/static/api/analyze.js");

const ENV = { GH_DISPATCH_TOKEN: "tok", GH_REPO: "me/repo", GH_REF: "main", ANALYZE_CODE: "gizli-kod-123" };
let calls;
let runs;
let dispatchStatus;

beforeEach(() => {
  Object.assign(process.env, ENV);
  calls = [];
  runs = [];
  dispatchStatus = 204;
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init });
    if (url.endsWith("/dispatches")) return new Response(null, { status: dispatchStatus });
    return new Response(JSON.stringify({ workflow_runs: runs }), { status: 200 });
  };
});

const post = (body) => handler.fetch(new Request("https://x/api/analyze", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
}));
const get = () => handler.fetch(new Request("https://x/api/analyze"));
const minutesAgo = (m) => new Date(Date.now() - m * 60000).toISOString();

test("düz kod: workflow full rejimində başladılır", async () => {
  runs = [{ status: "completed", conclusion: "success", event: "workflow_dispatch", created_at: minutesAgo(30) }];
  const r = await post({ code: ENV.ANALYZE_CODE });
  assert.equal(r.status, 202);
  assert.equal((await r.json()).ok, true);
  const d = calls.find((c) => c.url.endsWith("/dispatches"));
  assert.ok(d, "dispatch sorğusu getməlidir");
  assert.equal(d.url, "https://api.github.com/repos/me/repo/actions/workflows/analyze.yml/dispatches");
  assert.deepEqual(JSON.parse(d.init.body), { ref: "main", inputs: { mode: "full" } });
  assert.equal(d.init.headers.Authorization, "Bearer tok");
  assert.equal(r.headers.get("Cache-Control"), "no-store");
});

test("yanlış və ya boş kod: GitHub-a heç bir sorğu getmir", async () => {
  for (const body of [{ code: "yanlis" }, {}]) {
    const r = await post(body);
    assert.equal(r.status, 401);
    assert.equal((await r.json()).reason, "bad_code");
  }
  assert.equal(calls.length, 0);
});

test("token və ya kod qurulmayıbsa düymə bağlıdır", async () => {
  delete process.env.ANALYZE_CODE;
  const r = await post({ code: "" });
  assert.equal(r.status, 503);
  assert.equal((await r.json()).reason, "not_configured");
  const s = await (await get()).json();
  assert.equal(s.configured, false);
  assert.equal(calls.length, 0);
});

test("gedən iş varsa ikincisi başlamır", async () => {
  runs = [{ status: "in_progress", conclusion: null, event: "workflow_dispatch", created_at: minutesAgo(1) }];
  const r = await post({ code: ENV.ANALYZE_CODE });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).reason, "running");
  assert.ok(!calls.some((c) => c.url.endsWith("/dispatches")));
});

test("5 dəqiqə dolmayıbsa gözləmə vaxtı qaytarılır", async () => {
  runs = [{ status: "completed", conclusion: "success", event: "workflow_dispatch", created_at: minutesAgo(2) }];
  const r = await post({ code: ENV.ANALYZE_CODE });
  const b = await r.json();
  assert.equal(r.status, 429);
  assert.equal(b.reason, "cooldown");
  assert.ok(b.retry_after > 150 && b.retry_after <= 180, String(b.retry_after));
});

test("günlük limit", async () => {
  const today = new Date().toISOString().slice(0, 10);
  runs = Array.from({ length: 25 }, (_, i) => ({
    status: "completed", conclusion: "success", event: "workflow_dispatch",
    created_at: `${today}T00:${String(i).padStart(2, "0")}:00Z`,
  }));
  runs.sort((a, b) => b.created_at.localeCompare(a.created_at));
  if (Date.now() - Date.parse(runs[0].created_at) < 6 * 60000) return; // gecə yarısından dərhal sonra test mənasızdır
  const r = await post({ code: ENV.ANALYZE_CODE });
  const b = await r.json();
  assert.equal(r.status, 429);
  assert.equal(b.reason, "daily_limit");
});

test("işləməyən token ayrıca bildirilir", async () => {
  dispatchStatus = 403;
  const r = await post({ code: ENV.ANALYZE_CODE });
  assert.equal(r.status, 502);
  assert.equal((await r.json()).reason, "token");
});

test("vəziyyət: gedən iş göstərilir", async () => {
  runs = [{ status: "queued", conclusion: null, event: "workflow_dispatch", created_at: minutesAgo(0.5) }];
  const r = await get();
  const b = await r.json();
  assert.equal(b.running, true);
  assert.equal(b.run.status, "queued");
  assert.match(r.headers.get("Vercel-CDN-Cache-Control"), /max-age=10/);
});

test("başqa metodlar qəbul olunmur", async () => {
  const r = await handler.fetch(new Request("https://x/api/analyze", { method: "DELETE" }));
  assert.equal(r.status, 405);
});
