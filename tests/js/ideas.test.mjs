// İdeya kartının canlı hissəsi: yoxlama siyahısında qarşı səviyyə şərti və "Gözləyin" kartının addımları.
// app.js-dəki kod mətndən çıxarılır və sadə köməkçilərlə ayrıca işə salınır.
// İşə salmaq: node --test tests/js/*.test.mjs
import { test } from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";

const src = readFileSync(new URL("../../src/goldbt/site/static/app.js", import.meta.url), "utf8");
const cut = (from, to) => {
  const a = src.indexOf(from), b = src.indexOf(to, a);
  assert.ok(a > 0 && b > a, `app.js-də tapılmadı: ${from}`);
  return src.slice(a, b);
};
const S = {
  latest: {
    setup_rules: { min_room_atr: 0.5, by_horizon: { swing: { min_room_atr: 1.0 } } },
    timeframes: [{ tf: "H4", ok: true, score: -40, metrics: { atr: 26.31, rsi: 45 } }],
    fundamental: { score: -10, note: null },
  },
};
const stubs = `
  const isNum = (x) => typeof x === "number" && Number.isFinite(x);
  const px = (x) => x.toFixed(2), dist = (d) => px(d) + "$", pct = (x) => Math.round(x * 100) + "%", r2 = (x) => x + "R";
  const newsNear = () => null, regions = () => "ABŞ", NEWS_AHEAD_H = 4, simOf = () => null, when = String;
  const showIdeas = () => true;
`;
const { checklist, minRoomOf, waitSteps } = new Function("S", stubs
  + cut("  function minRoomOf(key)", "  // min_atr_rank: giriş TF-in ATR-i son 500")
  + cut("  const waits = () =>", "  function waitCard(w)")
  + cut("  function checklist(s, st, p)", "  const MARK = {")
  + "\nreturn { checklist, minRoomOf, waitSteps };")(S);

const idea = { horizon_key: "swing", tf: "H4", direction: "SATIŞ", tf_confirms: true, fund_agrees: true, opposite: 3565 };
const wall = (p, s = idea) => checklist(s, { key: "in" }, p).find((i) => /[Dd]əstək|[Mm]üqavimət/.test(i.text));

test("yoxlama siyahısı: qarşı səviyyə canlı qiymətlə yoxlanılır", () => {
  assert.equal(minRoomOf("swing"), 1.0);
  assert.equal(minRoomOf("scalp"), 0.5);
  assert.deepEqual(wall(3597.59), { ok: true, text: "Dəstək 3565.00 kifayət qədər uzaqdır: 32.59$ (ən azı 26.31$)" });
  // Analizdən sonra qiymət dəstəyə yaxınlaşıb: satış artıq risklidir.
  assert.deepEqual(wall(3575), { ok: false, text: "Qiymət dəstək 3565.00 səviyyəsinə yaxınlaşıb (10.00$): buradan satış risklidir" });
  assert.equal(wall(3560).ok, null); // keçilib, amma şam hələ bağlanmayıb
  assert.match(wall(3597, { ...idea, opposite: null }).text, /yaxın dəstək yoxdur/);
  assert.equal(wall(3590, { ...idea, direction: "ALIŞ", opposite: 3600 }).ok, false);
});

test("gözləmə: geri çəkilmə zonası və qırılma canlı məsafə ilə", () => {
  const w = { tf: "H4", direction: "SATIŞ", level: 3588.6, min_gap: 26, free_from: 3614.6, zone: 3640, break_level: 3588.6 };
  const [pull, brk] = waitSteps(w, 3597.6);
  assert.match(pull.text, /3614\.60–3640\.00 zonasına qalxsın \(3640\.00: müqavimət\)/);
  assert.equal(pull.live, "17.00$ qalır.");
  assert.match(brk.text, /H4 şamı 3588\.60 səviyyəsindən aşağı bağlansın\./);
  assert.equal(brk.live, "9.00$ qalır.");
  assert.equal(waitSteps(w, 3620)[0].met, true);
  assert.equal(waitSteps(w, 3645)[0].met, false);         // zona keçilib
  assert.match(waitSteps(w, 3580)[1].live, /şamının bağlanmasını gözləyin/);
  // Səviyyələr bir-birinə yaxındırsa geri çəkilmə vəd olunmur; sonrakı yaxın dəstək yazılır.
  const [none, far] = waitSteps({ ...w, free_from: null, zone: null, break_level: 3561.8 }, 3597.6);
  assert.match(none.text, /yer açılmır/);
  assert.match(far.text, /3588\.60 səviyyəsindən sonra da yaxın dəstək var/);
  // Alışda güzgü.
  const buy = waitSteps({ tf: "M15", direction: "ALIŞ", level: 3605, min_gap: 5, free_from: 3600, zone: 3590, break_level: 3605 }, 3603);
  assert.match(buy[0].text, /3590\.00–3600\.00 zonasına ensin \(3590\.00: dəstək\)/);
  assert.match(buy[1].text, /3605\.00 səviyyəsindən yuxarı bağlansın/);
});
