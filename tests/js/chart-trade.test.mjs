// Tarixçədəki bağlanmış əməliyyatın qrafikdə göstərilməsi: anın düşdüyü şam, taymfreym seçimi, müddətin yazılışı.
// app.js-dəki kod mətndən çıxarılır və ayrıca işə salınır.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../src/goldbt/site/static/app.js", import.meta.url), "utf8");
const a = src.indexOf("  const NY = (() => {"); // dayBucket bazarın bağlı saatlarına baxır
const b = src.indexOf("  // Bağlanmış şamlar + analiz anında");
assert.ok(a > 0 && b > a, "barAt/pickTradeTF/levelsAt kodu app.js-də tapılmadı");
const { barAt, pickTradeTF, tradeDur, levelsAt } = new Function(src.slice(a, b) + "\nreturn { barAt, pickTradeTF, tradeDur, levelsAt };")();
const at = (s) => Date.parse(s) / 1000;

test("barAt: anın düşdüyü şam, qrafikdən əvvəl -1, sonra son şam", () => {
  const bars = [0, 1, 2, 3].map((i) => ({ time: at("2026-12-21T10:00:00Z") + i * 900 }));
  assert.equal(barAt(bars, "M15", at("2026-12-21T09:59:00Z")), -1);
  assert.equal(barAt(bars, "M15", at("2026-12-21T10:00:00Z")), 0);
  assert.equal(barAt(bars, "M15", at("2026-12-21T10:29:59Z")), 1);
  assert.equal(barAt(bars, "M15", at("2026-12-21T10:30:00Z")), 2);
  assert.equal(barAt(bars, "M15", at("2026-12-21T18:00:00Z")), 3);
  assert.equal(barAt([], "M15", at("2026-12-21T10:00:00Z")), -1);
});

test("barAt: D1-də bazar günü axşamkı sessiya bazar ertəsinin şamıdır", () => {
  const fri = at("2026-12-18T00:00:00Z"), mon = at("2026-12-21T00:00:00Z");
  const bars = [{ time: fri }, { time: mon }];
  assert.equal(barAt(bars, "D1", at("2026-12-18T15:00:00Z")), 0);
  assert.equal(barAt(bars, "D1", at("2026-12-20T23:30:00Z")), 1); // bazar günü axşam
  assert.equal(barAt(bars, "D1", at("2026-12-20T23:30:00Z") - 86400), 1); // şənbə də bazar ertəsinə aiddir
});

test("pickTradeTF: ≤60 şam və girişdən əvvəl ≥10 şam olan ən xırda taymfreym", () => {
  const spans = [
    ["M1", null], // əhatə etmir
    ["M5", { i0: 40, i1: 106, after: false }], // 66 şam: çox uzun
    ["M15", { i0: 200, i1: 222, after: false }],
    ["H1", { i0: 280, i1: 286, after: false }],
  ];
  assert.equal(pickTradeTF(spans), "M15");
  // Girişdən əvvəl kontekst yoxdur: növbəti taymfreym
  assert.equal(pickTradeTF([["M1", { i0: 3, i1: 20, after: false }], ["M5", { i0: 250, i1: 254, after: false }]]), "M5");
  // Heç biri uyğun deyil: əhatə edən ən iri
  assert.equal(pickTradeTF([["H1", { i0: 10, i1: 200, after: false }], ["H4", { i0: 100, i1: 175, after: false }], ["D1", null]]), "H4");
  assert.equal(pickTradeTF([["M1", null], ["D1", null]]), null);
});

test("pickTradeTF: çıxışı son şamdan sonra olan taymfreym yalnız çarə qalmayanda", () => {
  assert.equal(pickTradeTF([["M1", { i0: 100, i1: 299, after: true }], ["M5", { i0: 260, i1: 299, after: false }]]), "M5");
  assert.equal(pickTradeTF([["M5", { i0: 260, i1: 299, after: true }], ["M15", { i0: 290, i1: 299, after: true }]]), "M5");
});

test("pickTradeTF: giriş vaxtı yazılmayıbsa çıxış şamına görə", () => {
  assert.equal(pickTradeTF([["M1", { i0: null, i1: 5, after: false }], ["M5", { i0: null, i1: 120, after: false }]]), "M5");
});

test("tradeDur: dəqiqə, saat, gün", () => {
  assert.equal(tradeDur(20), "1 dəq");
  assert.equal(tradeDur(35 * 60), "35 dəq");
  assert.equal(tradeDur(3 * 3600), "3 saat");
  assert.equal(tradeDur(5.5 * 3600), "5 saat 30 dəq");
  assert.equal(tradeDur(50 * 3600), "2 gün 2 saat");
  assert.equal(tradeDur(72 * 3600), "3 gün");
});

// Mişarvari şamlar: diblər 99-da, zirvələr növbə ilə 107 və 111-də (k = 1).
function saw(n, from = 100) {
  const bars = [];
  for (let i = 0; i < n; i++) {
    const mid = from + [0, 3, 6, 3][i % 4] + (i % 8 === 2 ? 4 : 0); // hər 8 şamdan bir zirvə daha hündür
    bars.push({ high: mid + 1, low: mid - 1, close: mid });
  }
  return bars;
}

test("levelsAt: zirvələr müqavimət, diblər dəstəkdir; yaxın səviyyələr ATR-in yarısı ilə birləşir", () => {
  const r = levelsAt(saw(60), 60, 1, 104, 3);
  assert.ok(r.atr > 0);
  // Bütün diblər bir qrupdur; 107 və 111 arası ATR-in yarısından böyükdür, ayrı qalır.
  assert.deepEqual(r.support.map((x) => +x.toFixed(2)), [99]);
  assert.deepEqual(r.resistance.map((x) => +x.toFixed(2)), [107, 111]);
});

test("levelsAt: yalnız girişdən əvvəlki şamlar (sonrakı zirvə səviyyə olmur)", () => {
  const bars = saw(40);
  for (let i = 40; i < 60; i++) bars.push({ high: 131, low: 129, close: 130 }); // girişdən sonra çox yuxarıda
  bars[50] = { high: 140, low: 129, close: 130 }; // sonradan yaranan zirvə
  const before = levelsAt(bars, 40, 1, 104, 3);
  assert.ok(before.resistance.every((x) => x < 120), "girişdən sonrakı zirvə daxil olmamalıdır");
  const after = levelsAt(bars, 60, 1, 120, 3);
  assert.ok(after.resistance.some((x) => x > 135));
  assert.equal(levelsAt(saw(10), 10, 3, 104), null); // az şam: səviyyə yoxdur
});
