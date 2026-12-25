// Botun qrafiki: həftə sonu və bayram (bazar bağlı) barlarının gündaxili qrafikdən atılması.
// app.js-dəki marketShut kodu mətndən çıxarılır və ayrıca işə salınır.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../src/goldbt/site/static/app.js", import.meta.url), "utf8");
const a = src.indexOf("  const NY = (() => {");
const b = src.indexOf("  // Bağlanmış əməliyyatı qrafikdə göstərmək üçün");
assert.ok(a > 0 && b > a, "marketShut kodu app.js-də tapılmadı");
const PERIOD_S = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400 };
const { marketShut, setHolidays, holidayAt, closedAt, dayBucket } = new Function("PERIOD_S",
  src.slice(a, b) + "\nreturn { marketShut, setHolidays, holidayAt, closedAt, dayBucket };")(PERIOD_S);
const at = (s) => Date.parse(s) / 1000;

test("qış: cümə 22:00 UTC bağlanır, bazar 23:00 UTC açılır", () => {
  assert.equal(marketShut("H1", at("2026-12-11T21:00:00Z")), false);
  assert.equal(marketShut("H1", at("2026-12-11T22:00:00Z")), true);
  assert.equal(marketShut("H1", at("2026-12-12T12:00:00Z")), true);
  assert.equal(marketShut("H1", at("2026-12-13T22:00:00Z")), true);
  assert.equal(marketShut("H1", at("2026-12-13T23:00:00Z")), false);
  assert.equal(marketShut("M15", at("2026-12-13T22:45:00Z")), true);
  assert.equal(marketShut("M15", at("2026-12-13T23:00:00Z")), false);
});

test("yay: cümə 21:00 UTC bağlanır, bazar 22:00 UTC açılır", () => {
  assert.equal(marketShut("H1", at("2026-07-10T20:00:00Z")), false);
  assert.equal(marketShut("H1", at("2026-07-10T21:00:00Z")), true);
  assert.equal(marketShut("H1", at("2026-07-12T21:00:00Z")), true);
  assert.equal(marketShut("H1", at("2026-07-12T22:00:00Z")), false);
});

test("bazarın açıldığı saatı tutan H4 şamı qalır, tam bağlı olan atılır", () => {
  assert.equal(marketShut("H4", at("2026-12-13T20:00:00Z")), false); // 20:00–24:00, açılış 23:00
  assert.equal(marketShut("H4", at("2026-12-11T20:00:00Z")), false); // cümə, bağlanışdan əvvəl başlayır
  assert.equal(marketShut("H4", at("2026-12-12T00:00:00Z")), true);
  assert.equal(marketShut("H4", at("2026-12-13T16:00:00Z")), true);
});

test("iş günləri və D1 heç vaxt atılmır", () => {
  assert.equal(marketShut("M15", at("2026-12-14T12:00:00Z")), false);
  assert.equal(marketShut("M15", at("2026-12-16T22:15:00Z")), false); // gündəlik fasilə saatı: atılmır
  assert.equal(marketShut("D1", at("2026-12-12T00:00:00Z")), false);
});

test("bayram: Milad gecəsi 18:45 UTC-dən bazar axşamına qədər bağlıdır", () => {
  const xmas = { from: at("2026-12-24T18:45:00Z"), to: at("2026-12-27T23:00:00Z"), name: "Milad bayramı" };
  assert.equal(marketShut("M15", at("2026-12-25T04:30:00Z")), false); // siyahı gəlməyib: yalnız həftə sonu
  setHolidays([xmas]); // keş təmizlənir
  assert.equal(marketShut("M15", at("2026-12-24T18:30:00Z")), false);
  assert.equal(marketShut("M15", at("2026-12-24T18:45:00Z")), true);
  assert.equal(marketShut("M15", at("2026-12-25T04:30:00Z")), true);
  assert.equal(marketShut("H4", at("2026-12-24T16:00:00Z")), false); // bağlanışdan əvvəl başlayır
  assert.equal(marketShut("H4", at("2026-12-24T20:00:00Z")), true);
  assert.equal(marketShut("M15", at("2026-12-27T23:00:00Z")), false);
  assert.equal(holidayAt(at("2026-12-25T10:00:00Z")).name, "Milad bayramı");
  assert.equal(closedAt(at("2026-12-28T00:00:00Z")), false);
  setHolidays(undefined); // köhnə latest.json: sahə yoxdur
  assert.equal(marketShut("M15", at("2026-12-25T04:30:00Z")), false);
});

test("D1: bazar və bayram axşamı növbəti iş gününün şamına düşür", () => {
  const day = (s) => at(`${s}T00:00:00Z`);
  setHolidays([]);
  assert.equal(dayBucket(at("2026-12-13T23:30:00Z")), day("2026-12-14"));
  assert.equal(dayBucket(at("2026-12-12T10:00:00Z")), day("2026-12-14"));
  assert.equal(dayBucket(at("2026-12-16T10:00:00Z")), day("2026-12-16"));
  setHolidays([{ from: at("2025-12-31T22:00:00Z"), to: at("2026-01-01T23:00:00Z"), name: "Yeni il" },
    { from: at("2026-12-24T18:45:00Z"), to: at("2026-12-27T23:00:00Z"), name: "Milad bayramı" }]);
  assert.equal(dayBucket(at("2026-01-01T23:30:00Z")), day("2026-01-02"));
  assert.equal(dayBucket(at("2026-12-25T10:00:00Z")), day("2026-12-28"));
  assert.equal(dayBucket(at("2026-12-24T10:00:00Z")), day("2026-12-24"));
  setHolidays([]);
});

// Bazarın vəziyyəti: təqvim + analizin öz qeydi. Kod app.js-dən götürülür, saat testdə verilir.
const c = src.indexOf("  const closedNow = () =>"), d = src.indexOf("  // Başqa alətin rəqəmləri onun öz dəqiqliyi");
const e = src.indexOf("  function lastPriceDue() {"), f = src.indexOf("  async function pollLive() {");
assert.ok(c > 0 && d > c && e > 0 && f > e, "marketOpen/lastPriceDue kodu app.js-də tapılmadı");
function market(now, latest, liveAt = 0) {
  const clock = class extends Date { static now() { return Date.parse(now); } };
  return new Function("PERIOD_S", "S", "Date", "SHUT_MS", "when",
    `${src.slice(a, b)}\n${src.slice(c, d)}\n${src.slice(e, f)}
    setHolidays([{ from: ${at("2026-12-24T18:45:00Z")}, to: ${at("2026-12-27T23:00:00Z")}, name: "Milad bayramı" }]);
    return { open: marketOpen(), text: closedText(), due: lastPriceDue() };`)(
    PERIOD_S, { latest, liveAt }, clock, 30 * 60 * 1000, (ms) => new Date(ms).toISOString().slice(0, 16));
}

test("bayramda bazar bağlıdır, analizin \"açıqdır\" qeydi olsa da", () => {
  const r = market("2026-12-25T05:00:00Z", { market_open: true, generated_utc: "2026-12-24T12:00:00Z" });
  assert.equal(r.open, false);
  assert.equal(r.text, "Bazar bağlıdır (Milad bayramı), açılış 2026-12-27T23:00.");
  assert.equal(r.due, true); // analiz bağlanışdan əvvəldir: son qiymət lazımdır
  const again = market("2026-12-25T05:00:00Z", { market_open: true, generated_utc: "2026-12-24T12:00:00Z" }, at("2026-12-25T04:45:00Z") * 1000);
  assert.equal(again.due, false); // yarım saat keçməyib
});

test("bağlı vaxtda edilmiş analiz açılışdan sonra saytı \"bağlı\" saxlamır", () => {
  const latest = { market_open: false, generated_utc: "2026-12-25T05:10:00Z" };
  assert.deepEqual([market("2026-12-25T06:00:00Z", latest).open, market("2026-12-25T06:00:00Z", latest).due], [false, false]);
  assert.equal(market("2026-12-27T23:01:00Z", latest).open, true);
  assert.equal(market("2026-12-27T23:01:00Z", latest).due, false);
  // Növbəti həftə sonu: köhnə analizin qiyməti artıq son qiymət deyil.
  assert.equal(market("2027-01-09T10:00:00Z", latest).due, true);
  assert.equal(market("2027-01-09T10:00:00Z", latest).text, "Bazar bağlıdır.");
});

test("iş saatında data kəsilibsə, analizin \"bağlıdır\" qeydi qalır", () => {
  assert.equal(market("2026-12-22T12:05:00Z", { market_open: false, generated_utc: "2026-12-22T12:00:00Z" }).open, false);
  assert.equal(market("2026-12-22T12:05:00Z", { market_open: true, generated_utc: "2026-12-22T12:00:00Z" }).open, true);
});
