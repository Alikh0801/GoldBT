// GoldBT canlı qiymət: Twelve Data-dan seçilmiş alətin son 1 dəqiqəlik şamları (api/live?pair=xauusd|eurusd).
// Yalnız siyahıdakı alətlər soruşulur; cavabda alətin açarı və simvolu var ki, sayt başqa alətin
// qiymətini qəbul etməsin. Açar (TWELVEDATA_API_KEY) yalnız serverdədir, brauzerə düşmür.
// Sayt 45 saniyədə bir soruşur, cavab Vercel CDN-də 40 saniyə saxlanır: saytı neçə nəfər açsa da
// Twelve Data-ya hər regiondan 45 saniyədə təxminən bir sorğu gedir.
// Günlük limit qorunur: istifadə həddə yaxınlaşanda canlı yenilənmə dayanır ki,
// "Yeni analiz et" düyməsi ilə başladılan analizlərə sorğu qalsın.

const TD = "https://api.twelvedata.com";
// config.yaml / config.eurusd.yaml ilə eyni: Twelve Data simvolu və qiymətin rəqəm sayı.
export const PAIRS = {
  xauusd: { symbol: "XAU/USD", digits: 2 },
  eurusd: { symbol: "EUR/USD", digits: 5 },
};
const BARS = 240;                       // son 4 saat
const FRESH_S = 40;                     // CDN-də saxlanma, saniyə (saytın 45 saniyəlik sorğusundan bir az az)
const USAGE_EVERY_MS = 30 * 60 * 1000;  // günlük istifadəni yoxlama tezliyi (hər yoxlama 1 sorğudur)
// Analizlər üçün saxlanan sorğu: gündə ən çox 25 analiz (api/analyze) × ~5 sorğu + həftəlik yoxlama.
const RESERVE = 150;

let usage = { at: 0, daily: null, limit: null };

async function td(path, key) {
  const r = await fetch(TD + path, { headers: { Authorization: `apikey ${key}` } });
  let body = null;
  try { body = await r.json(); } catch { /* boş cavab */ }
  if (!r.ok || !body || body.status === "error") {
    const err = new Error((body && body.message) || `HTTP ${r.status}`);
    err.code = (body && body.code) || r.status;
    throw err;
  }
  return body;
}

function reply(body, cdnSeconds) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: {
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "public, max-age=0, must-revalidate",
      "Vercel-CDN-Cache-Control": `max-age=${cdnSeconds}`,
    },
  });
}

const toEpoch = (s) => Math.floor(Date.parse(s.replace(" ", "T") + "Z") / 1000);
export const roundTo = (x, digits) => Number(Number(x).toFixed(digits));

export default {
  async fetch(request) {
    const key = process.env.TWELVEDATA_API_KEY;
    const now = new Date();
    // Parametr yoxdursa qızıl (köhnə səhifələr üçün). CDN hər alətin cavabını ayrıca saxlayır (URL fərqlidir).
    const pair = (request && new URL(request.url).searchParams.get("pair")) || "xauusd";
    const inst = Object.hasOwn(PAIRS, pair) ? PAIRS[pair] : null;
    if (!inst) return reply({ ok: false, reason: "bad_pair" }, 300);
    const meta = { pair, symbol: inst.symbol };
    if (!key) return reply({ ok: false, reason: "no_key", ...meta }, 300);
    try {
      if (Date.now() - usage.at > USAGE_EVERY_MS) {
        const u = await td("/api_usage", key);
        usage = { at: Date.now(), daily: Number(u.daily_usage), limit: Number(u.plan_daily_limit) };
      }
      if (usage.limit && usage.daily >= usage.limit - RESERVE) {
        return reply({ ok: false, reason: "budget", generated: now.toISOString(), ...meta }, 900);
      }
      const q = new URLSearchParams({
        symbol: inst.symbol, interval: "1min", outputsize: String(BARS), timezone: "UTC", order: "ASC",
      });
      const data = await td(`/time_series?${q}`, key);
      if (usage.daily !== null) usage.daily += 1;
      const bars = { t: [], o: [], h: [], l: [], c: [] };
      for (const v of data.values || []) {
        bars.t.push(toEpoch(v.datetime));
        bars.o.push(roundTo(v.open, inst.digits));
        bars.h.push(roundTo(v.high, inst.digits));
        bars.l.push(roundTo(v.low, inst.digits));
        bars.c.push(roundTo(v.close, inst.digits));
      }
      const last = bars.t[bars.t.length - 1];
      const open = Boolean(last) && now.getTime() / 1000 - last < 30 * 60;
      return reply({
        ok: true, ...meta, generated: now.toISOString(), market_open: open,
        price: bars.c[bars.c.length - 1] ?? null, bars,
      }, open ? FRESH_S : 600);
    } catch (err) {
      return reply({ ok: false, reason: err.code === 429 ? "rate" : "error", generated: now.toISOString(), ...meta }, 30);
    }
  },
};
