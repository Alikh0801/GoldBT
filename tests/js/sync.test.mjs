// api/sync: cihazlar arası eyniləşdirmə — kod yoxlaması, birləşdirmə və yaddaşa yazma.
// Yaddaş (Vercel Blob) burada yaddaşdakı saxta anbarla əvəz olunur.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test, beforeEach } from "node:test";
import assert from "node:assert/strict";

const { makeHandler, mergeDocs, cleanDoc, emptyDoc, HIST_MAX } = await import("../../src/goldbt/site/static/api/_sync.js");
const { resetFails } = await import("../../src/goldbt/site/static/api/_code.js");

const CODE = "gizli-kod-123";
let blob; // { doc, etag } | null
let writes;
let raceOnce;
let weak; // böyük faylda Blob oxunan etag-i "W/..." kimi qaytarır

const store = {
  ready: () => true,
  async read() { return blob ? { doc: JSON.parse(JSON.stringify(blob.doc)), etag: weak ? `W/${blob.etag}` : blob.etag } : null; },
  async write(doc, etag) {
    if (raceOnce) { // başqa cihaz bizdən qabaq yazır
      const other = raceOnce; raceOnce = null;
      blob = { doc: other, etag: "e-race" };
    }
    if (etag ? !blob || blob.etag !== etag : blob) throw Object.assign(new Error("precondition"), { conflict: true });
    writes += 1;
    blob = { doc: JSON.parse(JSON.stringify(doc)), etag: `e${writes}` };
  },
  conflict: (err) => Boolean(err.conflict),
};
const handler = makeHandler(store);

beforeEach(() => {
  process.env.ANALYZE_CODE = CODE;
  blob = null;
  writes = 0;
  raceOnce = null;
  weak = false;
  resetFails();
});

const post = (body) => handler.fetch(new Request("https://x/api/sync", {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
}));
const T = (id, extra = {}) => ({ id, entry: 3700, sl: 3690, tp: 3720, style: "intraday", risk0: 10, added: "2026-12-14T10:00:00.000Z", ...extra });

test("yanlış və ya boş kod: heç nə oxunmur, yazılmır", async () => {
  blob = { doc: { v: 2, trades: [T("aaaa1")], gone: [], prefs: null }, etag: "e0" };
  for (const body of [{ code: "yanlis", doc: {} }, { doc: {} }]) {
    const r = await post(body);
    assert.equal(r.status, 401);
    const b = await r.json();
    assert.equal(b.reason, "bad_code");
    assert.equal(b.doc, undefined);
  }
  assert.equal(writes, 0);
});

test("kod və ya yaddaş qurulmayıbsa: not_configured", async () => {
  delete process.env.ANALYZE_CODE;
  const r = await post({ code: CODE, doc: {} });
  assert.equal(r.status, 503);
  assert.equal((await r.json()).reason, "not_configured");
  process.env.ANALYZE_CODE = CODE;
  const r2 = await makeHandler({ ...store, ready: () => false }).fetch(new Request("https://x/api/sync", { method: "POST", body: "{}" }));
  assert.equal((await r2.json()).reason, "not_configured");
});

test("noutbukda əlavə edilən əməliyyat telefonda görünür", async () => {
  const laptop = await (await post({ code: CODE, doc: { v: 2, trades: [T("lap01")], gone: [] } })).json();
  assert.equal(laptop.ok, true);
  assert.equal(writes, 1);
  const phone = await (await post({ code: CODE, doc: { v: 2, trades: [], gone: [] } })).json();
  assert.deepEqual(phone.doc.trades.map((t) => t.id), ["lap01"]);
  assert.equal(writes, 1, "yeni heç nə yoxdursa yazılmır");
});

test("hər iki cihazın əməliyyatları birləşir, sonrakı dəyişiklik qalib gəlir", async () => {
  await post({ code: CODE, doc: { trades: [T("lap01"), T("both1", { sl: 3690, upd: "2026-12-14T10:00:00.000Z" })] } });
  const r = await (await post({ code: CODE, doc: {
    trades: [T("phn01", { added: "2026-12-14T11:00:00.000Z" }), T("both1", { sl: 3700, upd: "2026-12-14T12:00:00.000Z" })],
  } })).json();
  assert.deepEqual(r.doc.trades.map((t) => t.id).sort(), ["both1", "lap01", "phn01"]);
  assert.equal(r.doc.trades.find((t) => t.id === "both1").sl, 3700);
  // Köhnə variantı göndərən cihaz yenisini alır.
  const old = await (await post({ code: CODE, doc: { trades: [T("both1", { sl: 3690, upd: "2026-12-14T10:00:00.000Z" })] } })).json();
  assert.equal(old.doc.trades.find((t) => t.id === "both1").sl, 3700);
});

test("silinən əməliyyat başqa cihazdan geri qayıtmır", async () => {
  await post({ code: CODE, doc: { trades: [T("del01"), T("keep1")] } });
  await post({ code: CODE, doc: { trades: [T("keep1")], gone: [{ id: "del01", upd: "2026-12-14T13:00:00.000Z" }] } });
  const r = await (await post({ code: CODE, doc: { trades: [T("del01"), T("keep1")] } })).json();
  assert.deepEqual(r.doc.trades.map((t) => t.id), ["keep1"]);
  assert.deepEqual(r.doc.gone, [{ id: "del01", upd: "2026-12-14T13:00:00.000Z" }]);
});

test("bağlanma (closed, exit) saxlanır və tarixçə 300 ilə məhdudlaşır", async () => {
  const many = Array.from({ length: HIST_MAX + 5 }, (_, i) => T(`h${String(i).padStart(4, "0")}`, {
    closed: new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString(), exit: 3710,
  }));
  const r = await (await post({ code: CODE, doc: { trades: [...many, T("open1")] } })).json();
  const closed = r.doc.trades.filter((t) => t.closed);
  assert.equal(closed.length, HIST_MAX);
  assert.ok(!closed.some((t) => t.id === "h0000"), "ən köhnələr atılır");
  assert.ok(r.doc.trades.some((t) => t.id === "open1" && !t.closed));
  assert.equal(closed[0].exit, 3710);
});

test("qatlar və görünüş: sonra dəyişdirilən qalib gəlir", async () => {
  await post({ code: CODE, doc: { prefs: { layers: { st: true, ema20: false }, view: "tv", upd: "2026-12-14T10:00:00.000Z" } } });
  const older = await (await post({ code: CODE, doc: { prefs: { layers: { st: false }, view: "bot", upd: "2026-12-14T09:00:00.000Z" } } })).json();
  assert.deepEqual(older.doc.prefs, { layers: { ema20: false, st: true }, view: "tv", online: null, upd: "2026-12-14T10:00:00.000Z" });
  const newer = await (await post({ code: CODE, doc: { prefs: { layers: { st: false }, view: "bot", upd: "2026-12-14T11:00:00.000Z" } } })).json();
  assert.equal(newer.doc.prefs.view, "bot");
});

test("pozulmuş və ya artıq sahələr atılır", () => {
  const d = cleanDoc({
    trades: [
      T("ok001", { evil: "<script>", style: "<b>" }),
      { id: "bad", entry: 1, sl: 1, tp: 2 },          // id qısadır
      T("nan01", { entry: Number.NaN }),
      T("same1", { tp: 3700 }),                       // TP girişlə eyni
      "salam",
    ],
    gone: [{ id: "x1234", upd: "dünən" }],
    prefs: { layers: { st: "bəli", idea: false, rsi: false, nope: true }, view: "3d" },
  });
  assert.deepEqual(d.trades.map((t) => t.id), ["ok001"]);
  assert.equal(d.trades[0].style, null);
  assert.equal("evil" in d.trades[0], false);
  assert.deepEqual(d.gone, []);
  assert.deepEqual(d.prefs, { layers: { idea: false, rsi: false }, view: null, online: null, upd: null });
});

test("eyni anda iki cihaz yazanda heç biri itmir", async () => {
  await post({ code: CODE, doc: { trades: [T("first")] } });
  raceOnce = { v: 2, trades: [T("first"), T("other", { added: "2026-12-14T12:00:00.000Z" })], gone: [], prefs: null };
  const r = await (await post({ code: CODE, doc: { trades: [T("mine1", { added: "2026-12-14T13:00:00.000Z" })] } })).json();
  assert.equal(r.ok, true);
  assert.deepEqual(r.doc.trades.map((t) => t.id).sort(), ["first", "mine1", "other"]);
  assert.deepEqual(blob.doc.trades.map((t) => t.id).sort(), ["first", "mine1", "other"]);
});

test("böyük fayl: zəif etag (W/) yazmanı bloklamır", async () => {
  await post({ code: CODE, doc: { trades: [T("first")] } });
  weak = true;
  const r = await post({ code: CODE, doc: { trades: [T("second", { added: "2026-12-14T12:00:00.000Z" })] } });
  assert.equal(r.status, 200);
  assert.equal((await r.json()).ok, true);
  assert.deepEqual(blob.doc.trades.map((t) => t.id).sort(), ["first", "second"]);
  assert.equal(writes, 2);
});

test("birləşdirmə sıradan asılı deyil", () => {
  const a = cleanDoc({ trades: [T("aaaa1", { upd: "2026-12-14T10:00:00.000Z", sl: 3691 })], gone: [{ id: "cccc1", upd: "2026-12-14T09:00:00.000Z" }] });
  const b = cleanDoc({ trades: [T("aaaa1", { upd: "2026-12-14T10:00:00.000Z", sl: 3695 }), T("cccc1")] });
  assert.deepEqual(mergeDocs(a, b), mergeDocs(b, a));
  assert.deepEqual(mergeDocs(emptyDoc(), a), mergeDocs(a, emptyDoc()));
});

test("çox yanlış kod: müvəqqəti bağlanır", async (t) => {
  t.mock.timers.enable({ apis: ["setTimeout"] });
  for (let i = 0; i < 20; i++) {
    const p = post({ code: `yanlis${i}`, doc: {} });
    await new Promise((ok) => setImmediate(ok));
    t.mock.timers.tick(1000);
    assert.equal((await p).status, 401);
  }
  const r = await post({ code: CODE, doc: {} });
  assert.equal(r.status, 429);
  assert.equal((await r.json()).reason, "locked");
});

test("yalnız POST", async () => {
  const r = await handler.fetch(new Request("https://x/api/sync"));
  assert.equal(r.status, 405);
});

// ---------- alətlər: hər əməliyyat öz alətini daşıyır ----------
// Alət mexanizmi ümumidir: testdə ikinci alət şərtidir (xagusd). EUR/USD saytdan çıxarılıb (aşağıda).
const E = (id, extra = {}) => T(id, { pair: "xagusd", entry: 30.85, sl: 30.52, tp: 31.51, risk0: 0.33, ...extra });

test("əməliyyatın aləti saxlanır; yanlış yazılmış alət qəbul edilmir", async () => {
  const r = await (await post({ code: CODE, doc: { trades: [E("eur01"), T("xau01", { pair: "xauusd" }), T("old01"), T("bad01", { pair: "XAG/USD" })] } })).json();
  const by = Object.fromEntries(r.doc.trades.map((t) => [t.id, t.pair]));
  assert.deepEqual(by, { eur01: "xagusd", xau01: "xauusd", old01: null, bad01: null });
  assert.equal(r.doc.trades.find((t) => t.id === "eur01").entry, 30.85);
});

test("köhnə sayt əməliyyatı alətsiz göndərsə, alət əvvəlki variantdan qalır", async () => {
  await post({ code: CODE, doc: { trades: [E("eur02", { upd: "2026-12-14T10:00:00.000Z" })] } });
  // Köhnə səhifə əməliyyatı bağlayır (daha yeni), amma pair sahəsini bilmir.
  const legacy = { ...E("eur02"), closed: "2026-12-14T12:00:00.000Z", exit: 31.0, upd: "2026-12-14T12:00:00.000Z" };
  delete legacy.pair;
  const r = await (await post({ code: CODE, doc: { trades: [legacy] } })).json();
  const t = r.doc.trades.find((x) => x.id === "eur02");
  assert.equal(t.pair, "xagusd");
  assert.equal(t.exit, 31.0);
  // Birləşdirmə tərəflərin sırasından asılı deyil.
  const a = cleanDoc({ trades: [E("eur03", { upd: "2026-12-14T10:00:00.000Z" })] });
  const b = cleanDoc({ trades: [{ ...T("eur03"), upd: "2026-12-14T11:00:00.000Z" }] });
  assert.deepEqual(mergeDocs(a, b), mergeDocs(b, a));
  assert.equal(mergeDocs(a, b).trades[0].pair, "xagusd");
});

test("əməliyyatın lotu saxlanır: 0.01 addımla yuvarlanır, yanlış lot qəbul edilmir", async () => {
  const trades = [E("lot01", { lot: 0.13 }), E("lot02", { lot: 0.1300000001 }), T("lot03"), T("lot04", { lot: 0 }),
    T("lot05", { lot: "0.5" }), T("lot06", { lot: 250 }), T("lot07", { lot: 1.5 })];
  const r = await (await post({ code: CODE, doc: { trades } })).json();
  const by = Object.fromEntries(r.doc.trades.map((t) => [t.id, t.lot]));
  assert.deepEqual(by, { lot01: 0.13, lot02: 0.13, lot03: null, lot04: null, lot05: null, lot06: null, lot07: 1.5 });
});

test("köhnə sayt əməliyyatı lotsuz göndərsə, lot əvvəlki variantdan qalır", async () => {
  await post({ code: CODE, doc: { trades: [E("lot11", { lot: 0.14, upd: "2026-12-14T10:00:00.000Z" })] } });
  const legacy = { ...E("lot11"), closed: "2026-12-14T12:00:00.000Z", exit: 31.0, upd: "2026-12-14T12:00:00.000Z" };
  const r = await (await post({ code: CODE, doc: { trades: [legacy] } })).json();
  const t = r.doc.trades.find((x) => x.id === "lot11");
  assert.equal(t.lot, 0.14);
  assert.equal(t.exit, 31.0);
  // Yeni sayt lotu dəyişəndə yeni lot qalib gəlir.
  const r2 = await (await post({ code: CODE, doc: { trades: [{ ...t, lot: 0.2, upd: "2026-12-14T13:00:00.000Z" }] } })).json();
  assert.equal(r2.doc.trades.find((x) => x.id === "lot11").lot, 0.2);
});

test("tarixçə həddi hər alət üçün ayrıdır", async () => {
  const closed = (mk, prefix) => Array.from({ length: HIST_MAX + 3 }, (_, i) => mk(`${prefix}${String(i).padStart(4, "0")}`, {
    closed: new Date(Date.UTC(2026, 10, 1, 0, i)).toISOString(), exit: prefix === "e" ? 31.0 : 3710,
  }));
  const doc = cleanDoc({ trades: [...closed(E, "e"), ...closed(T, "x")] });
  const merged = mergeDocs(emptyDoc(), doc);
  const count = (p) => merged.trades.filter((t) => t.closed && (t.pair || "xauusd") === p).length;
  assert.equal(count("xagusd"), HIST_MAX);
  assert.equal(count("xauusd"), HIST_MAX);
});

test("online alət cihazlar arasında: sonra seçilən qalib gəlir, səhv dəyər atılır", async () => {
  await post({ code: CODE, doc: { prefs: { view: "bot", online: "xauusd", upd: "2026-12-14T10:00:00.000Z" } } });
  const r = await (await post({ code: CODE, doc: { prefs: { view: "bot", online: "xagusd", upd: "2026-12-14T11:00:00.000Z" } } })).json();
  assert.equal(r.doc.prefs.online, "xagusd");
  const old = await (await post({ code: CODE, doc: { prefs: { view: "tv", online: "xauusd", upd: "2026-12-14T09:00:00.000Z" } } })).json();
  assert.equal(old.doc.prefs.online, "xagusd");
  assert.equal(cleanDoc({ prefs: { online: "<b>x</b>" } }).prefs, null);
  assert.deepEqual(cleanDoc({ prefs: { online: "xagusd" } }).prefs, { layers: {}, view: null, online: "xagusd", upd: null });
});

test("köhnə sayt online sahəsini bilmir: daha yeni prefs gəlsə də online alət itmir", async () => {
  await post({ code: CODE, doc: { prefs: { view: "bot", online: "xagusd", upd: "2026-12-14T10:00:00.000Z" } } });
  const r = await (await post({ code: CODE, doc: { prefs: { layers: { st: true }, view: "tv", upd: "2026-12-14T12:00:00.000Z" } } })).json();
  assert.equal(r.doc.prefs.view, "tv");
  assert.equal(r.doc.prefs.online, "xagusd");
  const a = cleanDoc({ prefs: { view: "bot", online: "xagusd", upd: "2026-12-14T10:00:00.000Z" } });
  const b = cleanDoc({ prefs: { view: "tv", upd: "2026-12-14T12:00:00.000Z" } });
  assert.deepEqual(mergeDocs(a, b), mergeDocs(b, a));
});

// ---------- EUR/USD saytdan çıxarılıb: əməliyyatları serverdə silinir ----------
test("çıxarılmış alətin əməliyyatları silinir və başqa cihazdan geri qayıtmır", async () => {
  const eur = (id, extra = {}) => T(id, { pair: "eurusd", entry: 1.085, sl: 1.082, tp: 1.091, risk0: 0.003, upd: "2026-12-17T10:00:00.000Z", ...extra });
  const closedEur = eur("eur91", { closed: "2026-12-17T12:00:00.000Z", exit: 1.09, upd: "2026-12-17T12:00:00.000Z" });
  blob = { doc: { v: 2, trades: [eur("eur90"), closedEur, T("xau90", { pair: "xauusd" }), T("old90")], gone: [],
    prefs: { layers: { st: true }, view: "bot", online: "eurusd", upd: "2026-12-17T09:00:00.000Z" } }, etag: "e0" };
  // Hər hansı cihazın ilk eyniləşdirməsi (boş da olsa) serverdəki EUR/USD əməliyyatlarını silir.
  const r = await (await post({ code: CODE, doc: {} })).json();
  assert.deepEqual(r.doc.trades.map((t) => t.id).sort(), ["old90", "xau90"]);
  assert.deepEqual(r.doc.gone.map((g) => g.id).sort(), ["eur90", "eur91"]);
  assert.ok(r.doc.gone.every((g) => g.upd > "2026-12-17T12:00:00.000Z"));
  assert.equal(r.doc.prefs.online, null);
  assert.equal(r.doc.prefs.view, "bot");
  assert.equal(writes, 1);
  assert.deepEqual(blob.doc.trades.map((t) => t.id).sort(), ["old90", "xau90"]);
  // Köhnə nüsxəsi olan cihaz (telefon) əməliyyatları yenidən göndərir: geri qayıtmır, yazılmır.
  const again = await (await post({ code: CODE, doc: { trades: [eur("eur90"), closedEur, eur("eur92")] } })).json();
  assert.deepEqual(again.doc.trades.map((t) => t.id).sort(), ["old90", "xau90"]);
  assert.deepEqual(again.doc.gone.map((g) => g.id).sort(), ["eur90", "eur91", "eur92"]);
  assert.equal(writes, 2); // yalnız indiyə qədər görünməyən eur92-nin izi yazıldı
  const third = await (await post({ code: CODE, doc: { trades: [eur("eur90")] } })).json();
  assert.equal(third.doc.trades.length, 2);
  assert.equal(writes, 2); // dəyişiklik yoxdur: yazılmır
  // Qızılın əməliyyatı toxunulmazdır.
  assert.equal(third.doc.trades.find((t) => t.id === "xau90").pair, "xauusd");
});
