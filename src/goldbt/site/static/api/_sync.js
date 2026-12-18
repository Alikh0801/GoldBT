// "Mənim əməliyyatlarım"ın cihazlar arası eyniləşdirilməsi: yoxlama, birləşdirmə və sorğu emalı.
// Yaddaş (Vercel Blob) api/sync.js-də qoşulur; burada yalnız təmiz məntiq var ki, testlərdə yoxlanılsın.
//
// Sənəd: { v: 2, trades: [...], gone: [{ id, upd }], prefs: { layers, view, online, upd } }
//   trades — açıq və bağlanmış əməliyyatlar (hər birinin lotu ilə); gone — silinmiş əməliyyatların izi (başqa cihaz geri qaytarmasın);
//   prefs  — qrafikin qatları, görünüşü və online alət (ideyalar və canlı qiymət yalnız onun üçündür).
// Birləşdirmə: hər əməliyyat üçün ən son dəyişdirilmiş variant qalır (upd vaxtı), silinmə də dəyişiklikdir.
// Hər əməliyyat bir alətə aiddir (pair, məs. "xauusd"). Sahəsi olmayan əməliyyat köhnə saytdan gəlir
// (o vaxt yalnız qızıl idi). Köhnə sayt əməliyyatı alətsiz göndərsə, alət əvvəlki variantdan götürülür:
// əməliyyat başqa alətə keçmir.

import { BAD_CODE_DELAY_MS, locked, noteFail, sameCode, sleep } from "./_code.js";

export const PATH = "goldbt/sync.json";
export const HIST_MAX = 300;  // saytdakı kimi: hər alət üçün tarixçədə ən çox 300 bağlanmış əməliyyat
const OPEN_MAX = 200;
const GONE_MAX = 1000;
const TRADES_MAX = 2000;
const MAX_BODY = 600_000;
export const LEGACY_PAIR = "xauusd"; // alət sahəsi olmayan köhnə əməliyyatlar
// Saytdan çıxarılmış alətlər: onların əməliyyatları silinir (silinmə izi ilə, başqa cihaz geri qaytarmasın).
// EUR/USD 18 dekabr 2026-da çıxarıldı; istifadəçi əməliyyatlarının da silinməsini istədi.
export const REMOVED_PAIRS = ["eurusd"];
const TRIES = 3;
const LAYER_KEYS = ["ema20", "ema50", "ema200", "st", "rsi", "levels", "idea"];
const VIEWS = new Set(["bot", "tv"]);
const ISO_RE = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,3})?Z$/;
const ID_RE = /^[a-z0-9]{4,40}$/;
const STYLE_RE = /^[a-z_]{1,24}$/;
// Yalnız forma yoxlanılır, siyahı yox: yeni alət əlavə olunanda server onun əməliyyatlarını başqa alətə yazmasın.
const PAIR_RE = /^[a-z]{6}$/;

const price = (x) => typeof x === "number" && Number.isFinite(x) && x > 0 && x < 1e7;
// Lot: 0.01–100, 0.01 addımla (iki onluğa yuvarlanır). Lotsuz köhnə əməliyyatda null: sayt onu 0.01 sayır.
const LOT_MIN = 0.01, LOT_MAX = 100;
function lot(x) {
  if (typeof x !== "number" || !Number.isFinite(x)) return null;
  const r = Math.round(x * 100) / 100;
  return r >= LOT_MIN && r <= LOT_MAX ? r : null;
}
const iso = (x) => (typeof x === "string" && ISO_RE.test(x) ? x : null);
const stamp = (r) => r.upd || r.closed || r.added || "";

export function cleanTrade(t) {
  if (!t || typeof t !== "object" || typeof t.id !== "string" || !ID_RE.test(t.id)) return null;
  if (!price(t.entry) || !price(t.sl) || !price(t.tp) || t.tp === t.entry) return null;
  const out = {
    id: t.id, entry: t.entry, sl: t.sl, tp: t.tp,
    lot: lot(t.lot),
    pair: typeof t.pair === "string" && PAIR_RE.test(t.pair) ? t.pair : null,
    style: typeof t.style === "string" && STYLE_RE.test(t.style) ? t.style : null,
    risk0: price(t.risk0) ? t.risk0 : null,
    added: iso(t.added),
    upd: iso(t.upd),
  };
  if (iso(t.closed) && price(t.exit)) { out.closed = t.closed; out.exit = t.exit; }
  return out;
}

function cleanGone(g) {
  if (!g || typeof g !== "object" || typeof g.id !== "string" || !ID_RE.test(g.id) || !iso(g.upd)) return null;
  return { id: g.id, upd: g.upd };
}

export function cleanPrefs(p) {
  if (!p || typeof p !== "object") return null;
  const layers = {};
  if (p.layers && typeof p.layers === "object") {
    for (const k of LAYER_KEYS) if (typeof p.layers[k] === "boolean") layers[k] = p.layers[k];
  }
  const view = VIEWS.has(p.view) ? p.view : null;
  const online = typeof p.online === "string" && PAIR_RE.test(p.online) ? p.online : null;
  if (!Object.keys(layers).length && !view && !online) return null;
  return { layers, view, online, upd: iso(p.upd) };
}

export function cleanDoc(d) {
  const list = (x) => (Array.isArray(x) ? x : []);
  const src = d && typeof d === "object" ? d : {};
  return {
    v: 2,
    trades: list(src.trades).slice(0, TRADES_MAX).map(cleanTrade).filter(Boolean),
    gone: list(src.gone).slice(0, GONE_MAX * 2).map(cleanGone).filter(Boolean),
    prefs: cleanPrefs(src.prefs),
  };
}

export const emptyDoc = () => ({ v: 2, trades: [], gone: [], prefs: null });

// x y-dən yenidirmi? Vaxt bərabərdirsə: silinmə qalib gəlir, sonra sabit sıra (hər iki tərəf eyni nəticəyə gəlsin).
function newer(x, y) {
  const sx = stamp(x);
  const sy = stamp(y);
  if (sx !== sy) return sx > sy;
  if (Boolean(x.del) !== Boolean(y.del)) return Boolean(x.del);
  return JSON.stringify(x) > JSON.stringify(y);
}

const byTime = (k) => (a, b) => (a[k] || "").localeCompare(b[k] || "") || a.id.localeCompare(b.id);

// Köhnə saytın bilmədiyi sahələr: qalib variantda yoxdursa, əvvəlki variantdan götürülür.
const CARRY = ["pair", "lot"];

export function mergeDocs(a, b) {
  const best = new Map();
  const known = Object.fromEntries(CARRY.map((f) => [f, new Map()])); // hər əməliyyatın bu sahəsi olan ən yeni variantı
  const consider = (r) => {
    const cur = best.get(r.id);
    if (!cur || newer(r, cur)) best.set(r.id, r);
    for (const f of CARRY) {
      if (r[f] === null || r[f] === undefined) continue;
      const p = known[f].get(r.id);
      if (!p || newer(r, p)) known[f].set(r.id, r);
    }
  };
  for (const d of [a, b]) {
    for (const t of d.trades) consider(t);
    for (const g of d.gone) consider({ ...g, del: true });
  }
  // Alətsiz və ya lotsuz qalib variant (köhnə sayt) bu sahələri əvvəlki variantdan alır.
  const all = [...best.values()].map((r) => {
    if (r.del) return r;
    let out = r;
    for (const f of CARRY) {
      if ((out[f] === null || out[f] === undefined) && known[f].has(r.id)) out = { ...out, [f]: known[f].get(r.id)[f] };
    }
    return out;
  });
  const open = all.filter((r) => !r.del && !r.closed).sort(byTime("added")).slice(-OPEN_MAX);
  const closedBy = new Map();
  for (const r of all.filter((x) => !x.del && x.closed)) {
    const k = r.pair || LEGACY_PAIR;
    if (!closedBy.has(k)) closedBy.set(k, []);
    closedBy.get(k).push(r);
  }
  const closed = [...closedBy.values()].flatMap((list) => list.sort(byTime("closed")).slice(-HIST_MAX));
  const keep = new Set([...open, ...closed].map((r) => r.id));
  const trades = all.filter((r) => keep.has(r.id)).sort(byTime("added"));
  const gone = all.filter((r) => r.del).map(({ id, upd }) => ({ id, upd })).sort(byTime("upd")).slice(-GONE_MAX);
  let prefs = a.prefs || b.prefs;
  if (a.prefs && b.prefs) {
    const bWins = newer({ ...b.prefs, id: "p" }, { ...a.prefs, id: "p" });
    prefs = bWins ? b.prefs : a.prefs;
    // Online alətsiz qalib (köhnə sayt bu sahəni bilmir) seçimi əvvəlki variantdan alır: online alət itmir.
    const other = bWins ? a.prefs : b.prefs;
    if (!prefs.online && other.online) prefs = { ...prefs, online: other.online };
  }
  return { v: 2, trades, gone, prefs: prefs || null };
}

// Çıxarılmış alətin əməliyyatları silinmiş sayılır: siyahıdan çıxır, izi (gone) indiki vaxtla yazılır.
// İz əməliyyatın son dəyişikliyindən yenidir: köhnə nüsxə göndərən cihaz onu geri qaytarmır.
export function dropRemoved(doc, now) {
  const removed = new Set(REMOVED_PAIRS);
  const drop = doc.trades.filter((t) => removed.has(t.pair));
  const online = doc.prefs && removed.has(doc.prefs.online);
  if (!drop.length && !online) return doc;
  const ids = new Set(drop.map((t) => t.id));
  const gone = [...doc.gone.filter((g) => !ids.has(g.id)), ...drop.map((t) => ({ id: t.id, upd: now }))]
    .sort(byTime("upd")).slice(-GONE_MAX);
  return {
    ...doc,
    trades: doc.trades.filter((t) => !ids.has(t.id)),
    gone,
    prefs: online ? { ...doc.prefs, online: null } : doc.prefs,
  };
}

export const sameDoc = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// Fayl ~1 KB-dan böyüyəndə CDN onu sıxır və oxunan etag "zəif" olur: W/"abc".
// Şərtli yazma (ifMatch) isə yalnız "güclü" formanı qəbul edir: "abc". W/ ilə göndərilsə, yazma
// həmişə "ETag mismatch" ilə rədd olunur. Ona görə W/ prefiksi atılır (dəyər eynidir).
export const strongEtag = (e) => (typeof e === "string" ? e.replace(/^W\//, "") : e);

function json(status, body) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store" },
  });
}

// store: { ready(), read() → { doc, etag } | null, write(doc, etag), conflict(err) }
export function makeHandler(store) {
  return {
    async fetch(request) {
      if (request.method !== "POST") return json(405, { ok: false, reason: "method" });
      const expected = (process.env.ANALYZE_CODE || "").trim();
      if (!expected || !store.ready()) return json(503, { ok: false, reason: "not_configured" });
      const text = await request.text();
      if (text.length > MAX_BODY) return json(413, { ok: false, reason: "too_large" });
      let body;
      try { body = JSON.parse(text); } catch { return json(400, { ok: false, reason: "bad_json" }); }
      const code = body && typeof body.code === "string" ? body.code.trim() : "";
      if (locked()) return json(429, { ok: false, reason: "locked" });
      if (!code || !sameCode(code, expected)) {
        noteFail();
        await sleep(BAD_CODE_DELAY_MS);
        return json(401, { ok: false, reason: "bad_code" });
      }
      const incoming = cleanDoc(body.doc);
      try {
        for (let i = 0; i < TRIES; i++) {
          const cur = await store.read();
          const base = cur ? cleanDoc(cur.doc) : emptyDoc();
          const merged = dropRemoved(mergeDocs(base, incoming), new Date().toISOString());
          // Yeni heç nə yoxdursa yazılmır (yazma pulsuz limitdən sayılır).
          if (cur && sameDoc(merged, base)) return json(200, { ok: true, doc: merged });
          try {
            await store.write(merged, cur ? strongEtag(cur.etag) : null);
            return json(200, { ok: true, doc: merged });
          } catch (err) {
            if (!store.conflict(err)) throw err;
            // Başqa cihaz eyni anda yazıb: yenidən oxuyub birləşdiririk.
          }
        }
        console.warn(`api/sync: busy (${TRIES} cəhddə yazmaq alınmadı)`);
        return json(409, { ok: false, reason: "busy" });
      } catch (err) {
        console.error(`api/sync: ${err && err.name ? err.name : "Error"}: ${String(err && err.message || "").slice(0, 200)}`);
        return json(502, { ok: false, reason: "storage" });
      }
    },
  };
}
