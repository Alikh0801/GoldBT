// api/analyze.js: kod yoxlaması, qoruma qaydaları və GitHub-a gedən sorğu.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

const { default: handler } = await import("../../src/goldbt/site/static/api/analyze.js");

const ENV = { GH_DISPATCH_TOKEN: "ghp_test_9f3a7c", GH_REPO: "me/repo", GH_REF: "main", ANALYZE_CODE: "gizli-kod-123" };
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
    if (url.endsWith("/dispatches")) {
      if (dispatchStatus === 204) return new Response(null, { status: 204 });
      return new Response(JSON.stringify({ message: "Resource not accessible by personal access token" }), { status: dispatchStatus });
    }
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
  // alət göstərilməyibsə (köhnə səhifə) qızıl
  assert.deepEqual(JSON.parse(d.init.body), { ref: "main", inputs: { mode: "full", pair: "xauusd" } });
  assert.equal(d.init.headers.Authorization, `Bearer ${ENV.GH_DISPATCH_TOKEN}`);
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

test("işləməyən token ayrıca bildirilir, GitHub-ın kodu və mesajı ilə", async (t) => {
  const logged = [];
  t.mock.method(console, "error", (msg) => logged.push(msg));
  dispatchStatus = 403;
  const r = await post({ code: ENV.ANALYZE_CODE });
  assert.equal(r.status, 502);
  const b = await r.json();
  assert.equal(b.reason, "token");
  assert.equal(b.gh_status, 403);
  assert.equal(b.gh_message, "Resource not accessible by personal access token");
  assert.equal(logged.length, 1);
  assert.match(logged[0], /dispatch: GitHub 403/);
  assert.ok(!logged[0].includes(ENV.GH_DISPATCH_TOKEN), "token loga düşməməlidir");
  assert.ok(!JSON.stringify(b).includes(ENV.GH_DISPATCH_TOKEN), "token cavaba düşməməlidir");
});

test("repozitoriyanı görməyən token 404 ilə bildirilir", async (t) => {
  t.mock.method(console, "error", () => {});
  dispatchStatus = 404;
  const b = await (await post({ code: ENV.ANALYZE_CODE })).json();
  assert.equal(b.reason, "token");
  assert.equal(b.gh_status, 404);
});

test("səhv budaq (422) token problemi sayılmır", async (t) => {
  t.mock.method(console, "error", () => {});
  dispatchStatus = 422;
  const b = await (await post({ code: ENV.ANALYZE_CODE })).json();
  assert.equal(b.reason, "github");
  assert.equal(b.gh_status, 422);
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

test("alət: yalnız siyahıdakı alət GitHub-a ötürülür", async () => {
  runs = [{ status: "completed", conclusion: "success", event: "workflow_dispatch", created_at: minutesAgo(30) }];
  const r = await post({ code: ENV.ANALYZE_CODE, pair: "xauusd" });
  assert.equal(r.status, 202);
  assert.equal((await r.json()).pair, "xauusd");
  const d = calls.find((c) => c.url.endsWith("/dispatches"));
  assert.deepEqual(JSON.parse(d.init.body), { ref: "main", inputs: { mode: "full", pair: "xauusd" } });
  calls = [];
  // EUR/USD analizdən çıxarılıb: artıq qəbul olunmur.
  for (const pair of ["eurusd", "btcusd", "", null, 5, "EURUSD"]) {
    const bad = await post({ code: ENV.ANALYZE_CODE, pair });
    assert.equal(bad.status, 400, String(pair));
    assert.equal((await bad.json()).reason, "bad_pair");
  }
  assert.equal(calls.length, 0);
});

test("vəziyyət: gedən işin aləti işin adından oxunur", async () => {
  runs = [
    { status: "in_progress", conclusion: null, event: "workflow_dispatch", created_at: minutesAgo(1), display_title: "Analiz xauusd" },
    { status: "completed", conclusion: "success", event: "workflow_dispatch", created_at: minutesAgo(30), display_title: "XAUUSD analiz" },
  ];
  const s = await (await get()).json();
  assert.equal(s.running, true);
  assert.equal(s.run.pair, "xauusd");
  const r = await post({ code: ENV.ANALYZE_CODE, pair: "xauusd" });
  assert.equal(r.status, 409);
  assert.equal((await r.json()).pair, "xauusd");
  runs = runs.slice(1);  // köhnə iş: adında alət yoxdur, qızıl idi
  assert.equal((await (await get()).json()).run.pair, "xauusd");
  // Köhnə EUR/USD işi siyahıda olmayan alətdir: standart alət (qızıl) göstərilir.
  runs = [{ status: "completed", conclusion: "success", event: "workflow_dispatch", created_at: minutesAgo(5), display_title: "Analiz eurusd" }];
  assert.equal((await (await get()).json()).run.pair, "xauusd");
});
