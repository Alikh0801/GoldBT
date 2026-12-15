// Saytın server funksiyaları üçün ümumi kod yoxlaması (api/analyze və api/sync eyni ANALYZE_CODE-u işlədir).
// Altxətlə başlayan fayl Vercel-də ayrıca funksiya olmur, yalnız import olunur.

import { createHash, timingSafeEqual } from "node:crypto";

export const BAD_CODE_DELAY_MS = 800;
const WINDOW_MS = 10 * 60 * 1000;
const MAX_FAILS = 20;

// Uzunluğundan asılı olmayan sabit vaxtlı müqayisə.
export function sameCode(given, expected) {
  const h = (s) => createHash("sha256").update(String(s)).digest();
  return timingSafeEqual(h(given), h(expected));
}

// Kod təxmin etməyə qarşı: son 10 dəqiqədə çox yanlış kod yazılıbsa, müvəqqəti bağlanır.
// Sayğac funksiyanın yaddaşındadır (hər server nüsxəsinin öz sayğacı).
const fails = [];
function prune(now) {
  while (fails.length && now - fails[0] > WINDOW_MS) fails.shift();
}
export function locked(now = Date.now()) {
  prune(now);
  return fails.length >= MAX_FAILS;
}
export function noteFail(now = Date.now()) {
  prune(now);
  fails.push(now);
}
export function resetFails() {
  fails.length = 0;
}

export const sleep = (ms) => new Promise((ok) => setTimeout(ok, ms));
