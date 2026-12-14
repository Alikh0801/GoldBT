// Botun qrafiki: həftə sonu (bazar bağlı) barlarının gündaxili qrafikdən atılması.
// app.js-dəki marketShut kodu mətndən çıxarılır və ayrıca işə salınır.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../src/goldbt/site/static/app.js", import.meta.url), "utf8");
const a = src.indexOf("  const NY = (() => {");
const b = src.indexOf("  // Bazar günü və şənbə dəqiqələri");
assert.ok(a > 0 && b > a, "marketShut kodu app.js-də tapılmadı");
const PERIOD_S = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400 };
const marketShut = new Function("PERIOD_S", src.slice(a, b) + "\nreturn marketShut;")(PERIOD_S);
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
