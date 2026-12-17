// api/live.js: yalnız siyahıdakı alət soruşulur, qiymət alətin rəqəm sayı ilə, cavabda alət göstərilir.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

const { default: handler, PAIRS } = await import("../../src/goldbt/site/static/api/live.js");

let calls;
const minute = (d) => d.toISOString().slice(0, 16).replace("T", " ") + ":00";

beforeEach(() => {
  process.env.TWELVEDATA_API_KEY = "td_test_key";
  calls = [];
  globalThis.fetch = async (url, init = {}) => {
    calls.push({ url, init });
    if (url.includes("/api_usage")) return Response.json({ daily_usage: 10, plan_daily_limit: 800 });
    const sym = new URL(url).searchParams.get("symbol");
    const px = sym === "EUR/USD" ? "1.0834567" : "3612.4567";
    const t = minute(new Date(Date.now() - 60000));
    return Response.json({ values: [{ datetime: t, open: px, high: px, low: px, close: px }] });
  };
});

const live = (q = "") => handler.fetch(new Request(`https://x/api/live${q}`));

test("EUR/USD: 5 rəqəm, cavabda alət və simvol", async () => {
  const b = await (await live("?pair=eurusd")).json();
  assert.equal(b.ok, true);
  assert.equal(b.pair, "eurusd");
  assert.equal(b.symbol, "EUR/USD");
  assert.equal(b.price, 1.08346);
  const ts = calls.find((c) => c.url.includes("/time_series"));
  assert.equal(new URL(ts.url).searchParams.get("symbol"), "EUR/USD");
  assert.equal(ts.init.headers.Authorization, "apikey td_test_key");  // açar URL-də deyil
  assert.ok(!ts.url.includes("td_test_key"));
});

test("parametr yoxdursa qızıl (köhnə səhifələr), 2 rəqəm", async () => {
  const b = await (await live()).json();
  assert.equal(b.pair, "xauusd");
  assert.equal(b.symbol, "XAU/USD");
  assert.equal(b.price, 3612.46);
});

test("siyahıda olmayan alət Twelve Data-ya getmir", async () => {
  for (const q of ["?pair=btcusd", "?pair=__proto__", "?pair=constructor", "?pair=EURUSD"]) {
    const b = await (await live(q)).json();
    assert.equal(b.ok, false, q);
    assert.equal(b.reason, "bad_pair", q);
  }
  assert.equal(calls.length, 0);
  assert.deepEqual(Object.keys(PAIRS), ["xauusd", "eurusd"]);
});
