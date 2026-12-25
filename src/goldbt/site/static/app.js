/* GoldBT paneli: data/instruments.json-dan alətləri, data/<alət>/latest.json, candles.json, history.json-dan
   seçilmiş alətin analizini oxuyur və göstərir. */
(() => {
  "use strict";

  const LC = window.LightweightCharts;
  const C = {
    vault: "#101B33", ledger: "#18264A", rule: "#2A3A63", gold: "#E0B44C", parchment: "#ECE6D6",
    pewter: "#94A0BA", buy: "#4DB89A", sell: "#D9596B", neutral: "#B9BFCC",
    // Qızılı yalnız qiymətindir; ortalamalar ondan və alış/satış rənglərindən fərqlənir.
    ema20: "#6FB7E9", ema50: "#B794E6", ema200: "#ECE6D6",
    // RSI ayrıca paneldədir; mis rəngi qiymətin qızılısından və ortalamalardan seçilir.
    rsi: "#E8956A",
  };
  const REFRESH_MS = 5 * 60 * 1000;
  const LIVE_MS = 30 * 1000; // canlı qiymət 30 saniyədə bir (sayt ekranda açıq olanda saatda ~120 kredit)
  // İzləmədəki alət (offline, amma açıq əməliyyatı var): qiymət 15 dəqiqədən bir, saatda 4 kredit.
  const WATCH_MS = 15 * 60 * 1000;
  const SHUT_MS = 30 * 60 * 1000; // bazar bağlı olanda son qiymət ən çox yarım saatdan bir soruşulur
  const INTRADAY = new Set(["M1", "M5", "M15", "M30", "H1", "H4"]);
  const PERIOD_S = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400 };

  const S = {
    latest: null, candles: null, history: null, backtest: null,
    tf: null, chart: null, series: null, lines: [], liveLine: null, lastShown: null, hist: null,
    view: "bot", tvKey: null, panel: null,
    live: null, liveBars: null, liveTimer: null, liveAt: 0, tradeLines: [],
    online: null, viewMode: null, modeSig: null, modeNote: null, watch: {}, watchBusy: false,
  };
  // İkinci görünüş: TradingView vidceti (öz alətləri ilə). Botun xətləri öz qrafikimizdədir. Simvol alətdən gəlir.
  const TV_INTERVAL = { M1: "1", M5: "5", M15: "15", M30: "30", H1: "60", H4: "240", D1: "D", W1: "W", MN: "M" };
  try { const v = localStorage.getItem("goldbt.chart"); if (v === "bot" || v === "tv") S.view = v; } catch { /* yaddaş bağlıdır */ }
  // "Mənim əməliyyatlarım": istifadəçinin öz əməliyyatları (bindTrade yaddaşdan oxuyur).
  Object.assign(S, { trades: [], gone: [], selTrade: null, draft: null, draftSeed: null, closing: null, histAll: false });
  // Tarixçədən qrafikdə göstərilən bağlanmış əməliyyat və ondan əvvəlki görünüş (bağlananda geri qayıdır).
  Object.assign(S, { viewTrade: null, viewFrom: null });

  // ---------- alət (cüt) ----------
  // Sayt bir neçə aləti göstərir, amma hər dəfə yalnız birini: seçilmiş alətin datası, canlı qiyməti və əməliyyatları.
  // Alət dəyişəndə səhifə yenidən yüklənir: bir alətin qrafiki, taymerləri və rəqəmləri digərinə qarışmır.
  // Rejim: istifadəçi bir aləti əl ilə "online" edir, ideyalar və 30 saniyəlik canlı qiymət yalnız onun üçündür.
  // Qalan alətlər offline-dır; açıq əməliyyatı olan offline alət "izləmədədir": əməliyyatları seyrək qiymətlə izlənir.
  const ONLINE_KEY = "goldbt.online";
  const OLD_PAIR_KEY = "goldbt.pair"; // əvvəlki versiya son baxılan aləti saxlayırdı; indi sayt online alətlə açılır
  const MODE_TEXT = { online: "online", watch: "izləmədə", offline: "offline" };
  const PAIR_RE = /^[a-z]{6}$/;
  const LEGACY_PAIR = "xauusd"; // alət sahəsi olmayan köhnə əməliyyatlar qızıldır (sayt əvvəl yalnız onu göstərirdi)
  // Saytdan çıxarılmış alətlər (api/_sync.js ilə eyni): əməliyyatları bu cihazda da silinir, izi serverə gedir.
  const REMOVED_PAIRS = ["eurusd"];
  // data/instruments.json alınmasa: yalnız qızıl, köhnə data yolu ilə.
  const FALLBACK = {
    key: "xauusd", name: "XAUUSD", title: "Qızıl", digits: 2, lot_size: 100, unit: "unsiya", symbol: "XAU/USD",
    price_range: [500, 20000], calendar_countries: ["USD"], tradingview: "OANDA:XAUUSD", fundamentals: "gold",
  };
  const COUNTRY = {
    USD: "ABŞ", EUR: "Avrozona", GBP: "Böyük Britaniya", JPY: "Yaponiya", CHF: "İsveçrə",
    CAD: "Kanada", AUD: "Avstraliya", NZD: "Yeni Zelandiya", CNY: "Çin",
  };
  let INST = FALLBACK;   // seçilmiş alət
  let PAIR = INST.key;
  let PAIRS = [FALLBACK];
  let DATA = "data/";    // seçilmiş alətin data qovluğu
  let DIGITS = 2;        // qiymətin onluq rəqəmləri
  let CENT = 0.005;      // bundan kiçik qiymət fərqi sıfır sayılır (yarım ən kiçik addım)
  let PIP = null;        // valyuta cütündə məsafələr pip-lə (1 pip = 0.0001); qızılda dollarla
  let UNIT = 1;          // 0.01 lotda neçə vahid var: qızılda 1 unsiya
  const validInst = (p) => Boolean(p && typeof p === "object" && PAIR_RE.test(p.key) && typeof p.name === "string"
    && Number.isInteger(p.digits) && p.digits >= 0 && p.digits <= 6 && typeof p.lot_size === "number" && p.lot_size > 0
    && Array.isArray(p.price_range) && p.price_range.length === 2 && p.price_range.every((x) => typeof x === "number" && x > 0));
  function setInstrument(inst, base) {
    INST = { ...FALLBACK, symbol: null, ...inst };
    PAIR = INST.key;
    DATA = base;
    DIGITS = INST.digits;
    CENT = 0.5 / 10 ** DIGITS;
    PIP = DIGITS >= 4 ? 10 ** -(DIGITS - 1) : null;
    UNIT = INST.lot_size / 100;
  }
  const inRange = (x) => typeof x === "number" && Number.isFinite(x) && x >= INST.price_range[0] && x <= INST.price_range[1];
  const pairName = (key) => { const p = PAIRS.find((x) => x.key === key); return p ? p.symbol || p.name : String(key || "").toUpperCase(); };
  const regions = () => {
    const list = (INST.calendar_countries || ["USD"]).map((c) => COUNTRY[c] || c);
    return list.length > 1 ? `${list.slice(0, -1).join(", ")} və ${list[list.length - 1]}` : list[0];
  };
  // Bir neçə ölkənin xəbəri göstərilirsə, hansı ölkəyə aid olduğu yazılır.
  const evTitle = (e) => ((INST.calendar_countries || []).length > 1 && e.country ? `${e.country} ${e.title}` : e.title);

  // ---------- kiçik köməkçilər ----------
  const $ = (id) => document.getElementById(id);
  function h(tag, attrs, ...kids) {
    const el = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") el.className = v;
      else if (k === "style") el.setAttribute("style", v);
      else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      el.append(kid instanceof Node ? kid : String(kid));
    }
    return el;
  }
  const fill = (el, ...kids) => { el.replaceChildren(...kids.flat(Infinity).filter((k) => k !== null && k !== undefined && k !== false)); };

  const isNum = (x) => typeof x === "number" && Number.isFinite(x);
  const px = (x) => (isNum(x) ? x.toFixed(DIGITS) : "—");
  const signed = (x, nd = 0) => (isNum(x) ? (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(nd) : "—");
  // Lot: əməliyyatın həcmi, 0.01 addımla. 0.01 lot = UNIT vahid (qızılda 1 unsiya).
  // Lotu olmayan köhnə əməliyyatlar 0.01 sayılır (sayt əvvəl məbləğləri yalnız 0.01 lot üçün yazırdı).
  const LOT_MIN = 0.01, LOT_MAX = 100;
  const roundLot = (x) => Math.round(x * 100) / 100;
  const lotOk = (x) => isNum(x) && x >= LOT_MIN - 1e-9 && x <= LOT_MAX && Math.abs(x * 100 - Math.round(x * 100)) < 1e-6;
  const lotOf = (t) => (t && lotOk(t.lot) ? t.lot : LOT_MIN);
  const fmtLot = (x) => (isNum(x) ? x.toFixed(2) : "—");
  // Qiymət fərqi pulla, dollarla: fərq × lot × lot ölçüsü (standart 0.01 lot).
  const usd = (d, lot = LOT_MIN) => (isNum(d) ? (d * lot * INST.lot_size).toFixed(2) : "—");
  const usdSigned = (d, lot = LOT_MIN) => signed(isNum(d) ? d * lot * INST.lot_size : d, 2);
  // Qiymət məsafəsi: valyuta cütündə pip, qızılda unsiya başına dollar.
  const dist = (d) => (PIP ? `${isNum(d) ? (d / PIP).toFixed(1) : "—"} pip` : `${px(d)}$`);
  const priceFormat = () => ({ type: "price", precision: DIGITS, minMove: 1 / 10 ** DIGITS });
  const pct = (x) => (isNum(x) ? Math.round(x * 100) + "%" : "—");
  const tone = (score, thr = 15) => (!isNum(score) ? "is-neutral" : score >= thr ? "is-buy" : score <= -thr ? "is-sell" : "is-neutral");

  // Brauzerlərin "az" lokalı fərqli işlədiyi üçün tarix əl ilə formatlanır.
  const MON = ["yan", "fev", "mar", "apr", "may", "iyn", "iyl", "avq", "sen", "okt", "noy", "dek"];
  const two = (n) => String(n).padStart(2, "0");
  const fmtDate = (d, utc = false) => utc
    ? `${d.getUTCDate()} ${MON[d.getUTCMonth()]}, ${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`
    : `${d.getDate()} ${MON[d.getMonth()]}, ${two(d.getHours())}:${two(d.getMinutes())}`;
  const when = (iso) => (iso ? fmtDate(new Date(iso)) : "—");
  function ago(iso) {
    const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (mins < 1) return "indicə";
    if (mins < 60) return `${mins} dəq əvvəl`;
    const hrs = Math.round(mins / 60);
    if (hrs < 48) return `${hrs} saat əvvəl`;
    return `${Math.round(hrs / 24)} gün əvvəl`;
  }
  function inHours(iso) {
    const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
    if (mins < 0) return null;
    if (mins < 60) return `${mins} dəq sonra`;
    return `${Math.floor(mins / 60)} saat ${mins % 60} dəq sonra`;
  }

  // Diverging bar: -100..100 (və ya -1..1 üçün scale=1)
  function scaleBar(value, { lg = false, labels = false, max = 100 } = {}) {
    const v = isNum(value) ? Math.max(-max, Math.min(max, value)) / max : 0;
    const left = 50 + Math.min(0, v) * 50;
    const width = Math.abs(v) * 50;
    const t = tone(v * 100);
    const track = h("div", { class: "scale__track" },
      h("span", { class: "scale__zone" }),
      h("span", { class: `scale__fill ${t}`, style: `left:${left}%;width:${width}%` }),
      h("span", { class: "scale__mid" }),
      h("span", { class: "scale__mark", style: `left:${50 + v * 50}%` }));
    const root = h("div", { class: "scale" + (lg ? " scale--lg" : "") }, track);
    if (labels) {
      const names = ["Güclü satış", "Satış", "Neytral", "Alış", "Güclü alış"];
      const s = v * 100;
      const on = s <= -40 ? 0 : s <= -15 ? 1 : s < 15 ? 2 : s < 40 ? 3 : 4;
      root.append(h("div", { class: "scale__labels", "aria-hidden": "true" },
        names.map((n, i) => h("span", { class: i === on ? "on" : null }, n))));
    }
    return root;
  }
  function mini(value, max = 1) {
    const v = isNum(value) ? Math.max(-max, Math.min(max, value)) / max : 0;
    return h("span", { class: "mini", "aria-hidden": "true" },
      h("span", { class: tone(v * 100), style: `left:${50 + Math.min(0, v) * 50}%;width:${Math.abs(v) * 50}%` }));
  }

  async function getJSON(path) {
    const r = await fetch(path, { cache: "no-store" });
    if (!r.ok) throw new Error(`${path}: ${r.status}`);
    return r.json();
  }
  // Seçilmiş alətin faylı; yoxdursa (alət hələ analiz olunmayıb) null.
  async function getData(name) {
    const r = await fetch(DATA + name, { cache: "no-store" });
    if (r.status === 404) return null;
    if (!r.ok) throw new Error(`${DATA}${name}: ${r.status}`);
    return r.json();
  }

  // ---------- alət seçimi ----------
  // Ünvandakı ?pair=, sonra online alət, sonra standart. Siyahıda olmayan dəyər qəbul edilmir.
  const pickPair = (k) => (k ? PAIRS.find((x) => x.key === k) || null : null);
  async function boot() {
    let index = null;
    try { index = await getJSON("data/instruments.json"); } catch (err) { console.warn(err); }
    const list = index && Array.isArray(index.pairs) ? index.pairs.filter(validInst) : [];
    if (list.length) PAIRS = list;
    const url = new URL(location.href);
    const asked = url.searchParams.get("pair");
    let saved = null;
    try { saved = localStorage.getItem(ONLINE_KEY); localStorage.removeItem(OLD_PAIR_KEY); } catch { /* yaddaş bağlıdır */ }
    const def = pickPair(index && index.default) || PAIRS[0];
    S.online = (pickPair(saved) || def).key;
    const inst = pickPair(asked) || pickPair(S.online) || def;
    // Siyahı alınmayıbsa köhnə quruluş: yalnız qızıl, data/ qovluğunun özündə.
    setInstrument(inst, list.length ? `data/${inst.key}/` : "data/");
    if (asked && asked !== PAIR) { url.searchParams.delete("pair"); history.replaceState(null, "", url); }
    renderInstrument();
    renderPairs();
  }
  function pairUrl(key) {
    const url = new URL(location.href);
    url.searchParams.set("pair", key);
    return url.pathname + url.search + url.hash;
  }
  // Başlıqdakı alət seçimi: keçid səhifəni yenidən yükləyir (yeni vərəqdə də açmaq olar). Altında alətin rejimi.
  function renderPairs() {
    const nav = $("pairs");
    nav.hidden = PAIRS.length < 2;
    fill(nav, PAIRS.map((x) => {
      const m = modeOf(x.key);
      return h("a", {
        class: "pairs__item", href: pairUrl(x.key), "aria-current": x.key === PAIR ? "page" : null,
        title: `${x.title ? x.title + ": " : ""}${MODE_TEXT[m]}`,
        onclick: (e) => {
          if (e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
          e.preventDefault();
          if (x.key !== PAIR) location.assign(pairUrl(x.key)); // # və taymfreym saxlanır
        },
      }, h("span", { class: "pairs__name" }, x.symbol || x.name),
      h("span", { class: `pairs__sub is-${m}` }, h("i", { class: "pairs__dot", "aria-hidden": "true" }), MODE_TEXT[m]));
    }));
  }
  // Səhifədəki alətə bağlı yazılar.
  function renderInstrument() {
    const name = INST.symbol || INST.name;
    document.title = `GoldBT: ${INST.name} analizi`;
    document.documentElement.dataset.metal = PAIR === "xauusd" ? "gold" : "silver";
    $("ingot-stamp").textContent = name;
    if (!S.latest) $("ingot-price").textContent = PAIR === "xauusd" ? "0000.00" : (0).toFixed(DIGITS);
    $("tv-symbol").textContent = INST.tradingview;
    $("cal-title").textContent = `${regions()} üzrə yüksək təsirli xəbərlər`;
    $("howto-news").textContent = `Yaxın saatlarda ${regions()} üzrə yüksək təsirli xəbər varsa, xəbərdən əvvəl girməyin. ` +
      `${PAIR === "xauusd" ? "Qızıl" : "Məzənnə"} xəbər anında kəskin tərpənir.`;
    $("mt-units").textContent = PIP
      ? `Məbləğlər hər əməliyyatın öz lotu ilə hesablanır, dollarla (0.01 lot = ${UNIT} ${INST.unit}); məsafələr pip-lədir (1 pip = ${PIP.toFixed(DIGITS - 1)}).`
      : `Məbləğlər hər əməliyyatın öz lotu ilə hesablanır, dollarla (0.01 lot = ${UNIT} ${INST.unit}).`;
  }
  // Formadakı nümunə rəqəmlər cari qiymətə yaxın olsun.
  function renderPlaceholders() {
    const p = S.latest.price;
    const ex = (k) => `məs. ${px(Number((p * k).toFixed(DIGITS)))}`;
    $("mt-entry").placeholder = ex(1);
    $("mt-sl").placeholder = ex(0.997);
    $("mt-tp").placeholder = ex(1.008);
  }

  // ---------- rejim: online, izləmə, offline ----------
  // Online alət: ideyalar, 30 saniyəlik canlı qiymət, analiz düyməsi. Bir anda yalnız bir alət online olur.
  // İzləmə: offline alətdə açıq əməliyyat var; ideyalar gizlidir, qiymət 15 dəqiqədən bir gəlir, analiz etmək olar.
  // Offline: nə ideya, nə canlı qiymət; son analiz yalnız baxmaq üçündür.
  const openOf = (key) => S.trades.filter((t) => t.pair === key && !t.closed);
  function modeOf(key) {
    if (PAIRS.length < 2 || key === S.online) return "online";
    return openOf(key).length ? "watch" : "offline";
  }
  const MODE = () => modeOf(PAIR);
  const showIdeas = () => MODE() === "online";
  // Bazar bağlıdır (Nyu-York vaxtı ilə cümə 17:00 – bazar 18:00 və bayramlar): izləmə sorğusu getmir.
  const closedNow = () => closedAt(Date.now() / 1000);
  // Təqvimə görə açıqdırsa və analiz də canlı data görübsə. Analiz bazar bağlı olanda edilibsə, onun
  // "bağlıdır" qeydi açılışdan sonra keçmir; bağlı olmayan saatda edilibsə (data kəsilməsi), qeyd qalır.
  const marketOpen = () => !closedNow() && (S.latest.market_open || closedAt(Date.parse(S.latest.generated_utc) / 1000));
  function closedText() {
    const x = holidayAt(Date.now() / 1000);
    return x ? `Bazar bağlıdır (${x.name}), açılış ${when(x.to * 1000)}.` : "Bazar bağlıdır.";
  }
  // Başqa alətin rəqəmləri onun öz dəqiqliyi və lotu ilə yazılır (izləmə zolağı).
  function fmtFor(inst) {
    const d = inst.digits;
    const pip = d >= 4 ? 10 ** -(d - 1) : null;
    const unit = inst.lot_size / 100;
    return {
      px: (x) => (isNum(x) ? x.toFixed(d) : "—"),
      dist: (x) => (pip ? `${(x / pip).toFixed(1)} pip` : `${x.toFixed(d)}$`),
      money: (x, lot) => `${signed(x * (lot / LOT_MIN) * unit, 2)}$`,
      inRange: (x) => isNum(x) && x >= inst.price_range[0] && x <= inst.price_range[1],
    };
  }
  const MODE_NOTE_MS = 10 * 1000;
  // Səhifənin yuxarısındakı zolaq: baxılan alət online deyilsə, nə gizlədildiyi və onu online etmək düyməsi.
  function renderModebar() {
    const bar = $("modebar");
    const m = MODE();
    const name = INST.symbol || INST.name;
    const N = S.modeNote && Date.now() < S.modeNote.until ? S.modeNote : null;
    bar.className = `modebar is-${N && m === "online" ? "note" : m}`;
    if (m === "online") {
      bar.hidden = !N;
      fill(bar, N ? h("p", { class: "modebar__text", id: "mode-note", tabindex: "-1" }, N.msg) : null);
      return;
    }
    bar.hidden = false;
    const L = S.latest;
    const on = pairName(S.online);
    const n = openTrades().length;
    const text = m === "watch"
      ? [h("b", {}, `${name} izləmədədir`), `: ${n} açıq əməliyyat. İdeyalar gizlidir, qiymət 15 dəqiqədən bir yenilənir, `
        + `əməliyyatlarınız Qrafik bölməsində izlənir. Online alət: ${on}.`]
      : [h("b", {}, `${name} offline-dır`), `: ${L ? `son analiz ${when(L.generated_utc)}. ` : ""}`
        + `İdeyalar gizlidir, canlı qiymət gəlmir. Online alət: ${on}.`];
    fill(bar, h("p", { class: "modebar__text" }, text),
      h("button", { type: "button", class: "modebar__btn", "aria-label": `${name} online et`, onclick: () => setOnline(PAIR) }, "Online et"));
  }
  // Başqa alətlərdə açıq əməliyyat varsa: hər birinin qısa vəziyyəti, həmin alətin öz qiyməti ilə.
  function renderWatchbar() {
    const bar = $("watchbar");
    const list = PAIRS.filter((x) => x.key !== PAIR && modeOf(x.key) === "watch");
    bar.hidden = !list.length;
    fill(bar, list.map(watchItem));
  }
  function watchItem(inst) {
    const F = fmtFor(inst);
    const name = inst.symbol || inst.name;
    const W = S.watch[inst.key];
    const live = W && isNum(W.price) ? W : null;
    const p = live ? live.price : isNum(inst.price) ? inst.price : null;
    const at = live ? `canlı, ${fmtDate(new Date(live.t * 1000))}` : inst.generated_utc ? `analiz anında, ${when(inst.generated_utc)}` : "";
    const trades = openOf(inst.key);
    const MAX = 3;
    const line = (t) => {
      const s = t.tp > t.entry ? 1 : -1;
      const head = h("span", { class: s > 0 ? "is-buy" : "is-sell" }, `${s > 0 ? "Alış" : "Satış"} ${F.px(t.entry)}, ${fmtLot(lotOf(t))} lot`);
      if (p === null) return h("li", {}, head, `: SL ${F.px(t.sl)}, TP ${F.px(t.tp)}`);
      const toSL = s * (p - t.sl), toTP = s * (t.tp - p), move = s * (p - t.entry);
      const state = toSL <= 0 ? h("b", { class: "is-sell" }, "stop səviyyəsi keçilib")
        : toTP <= 0 ? h("b", { class: "is-buy" }, "TP səviyyəsi keçilib")
          : `stopa ${F.dist(toSL)}, TP-yə ${F.dist(toTP)} qalır`;
      return h("li", {}, head, ": ", h("span", { class: move > 0 ? "is-buy" : move < 0 ? "is-sell" : null }, F.money(move, lotOf(t))), ", ", state);
    };
    return h("div", { class: "watch" },
      h("p", { class: "watch__head" }, h("b", {}, `${name} izləmədədir`),
        `: ${trades.length} açıq əməliyyat.`, p !== null ? ` Qiymət ${F.px(p)}${at ? ` (${at})` : ""}.` : "",
        " ", h("a", { href: pairUrl(inst.key) }, "Əməliyyatlara bax")),
      h("ul", { class: "watch__list" }, trades.slice(-MAX).map(line),
        trades.length > MAX ? h("li", { class: "muted" }, `və daha ${trades.length - MAX} əməliyyat`) : null));
  }
  // İzləmədəki digər alətlərin qiyməti: hər biri 15 dəqiqədən bir, yalnız səhifə görünəndə və bazar açıq olanda.
  async function pollWatch() {
    if (S.watchBusy || document.hidden || closedNow()) return;
    S.watchBusy = true;
    try {
      for (const inst of PAIRS.filter((x) => x.key !== PAIR && modeOf(x.key) === "watch")) {
        const key = inst.key;
        const W = S.watch[key];
        if (W && Date.now() - W.at < WATCH_MS - 30 * 1000) continue;
        S.watch[key] = { ...(W || {}), at: Date.now() };
        try {
          const r = await fetch(`api/live?pair=${key}`);
          if (!r.ok) throw new Error(`api/live: ${r.status}`);
          const b = await r.json();
          // Cavab başqa alətə aiddirsə və ya qiymət həmin alətin aralığından kənardadırsa, götürülmür.
          if (b.pair !== key) throw new Error(`api/live: ${key} gözlənilirdi, ${b.pair} gəldi`);
          const bars = b.ok && b.bars && Array.isArray(b.bars.c) && b.bars.c.length ? b.bars : null;
          if (!bars) continue;
          const i = bars.c.length - 1;
          if (!fmtFor(inst).inRange(bars.c[i])) throw new Error("api/live: qiymət aralıqdan kənardadır");
          S.watch[key] = { at: Date.now(), price: bars.c[i], t: bars.t[i] + 60 };
        } catch (err) {
          console.warn(err);
        }
      }
    } finally {
      S.watchBusy = false;
    }
    renderWatchbar();
  }
  // Rejim əməliyyatlardan və online seçimindən asılıdır: onlar dəyişəndə çağırılır.
  function applyMode() {
    if (!S.online) return;
    renderModebar();
    renderWatchbar();
    const sig = PAIRS.map((x) => `${x.key}:${modeOf(x.key)}`).join(",");
    if (sig === S.modeSig) return;
    S.modeSig = sig;
    renderPairs();
    const m = MODE();
    if (m !== S.viewMode) {
      const first = S.viewMode === null;
      S.viewMode = m;
      if (m === "offline") { S.live = null; S.liveBars = null; }
      if (!first && S.latest) {
        renderStatus();
        renderIdeas();
        if (S.tf) setTF(S.tf); // qrafikdəki ideya qutuları
        applyLive();
      }
      if (!first && !S.latest && S.noData) renderEmpty();
      renderRun();
      scheduleLive();
    }
    pollWatch();
  }
  // İstifadəçi aləti online edir: əvvəlki online alət açıq əməliyyatı varsa izləməyə, yoxsa offline keçir.
  function setOnline(key, focusEl = null) {
    if (!pickPair(key) || key === S.online) return;
    const prev = S.online;
    S.online = key;
    try { localStorage.setItem(ONLINE_KEY, key); } catch { /* yaddaş bağlıdır */ }
    prefsChanged();
    const pm = modeOf(prev);
    S.modeNote = {
      msg: `${pairName(key)} online oldu: ideyalar və canlı qiymət yalnız onun üçündür. ` + (pm === "watch"
        ? `${pairName(prev)} izləmədədir: açıq əməliyyatları 15 dəqiqədən bir yenilənən qiymətlə izlənir.`
        : `${pairName(prev)} offline oldu.`),
      until: Date.now() + MODE_NOTE_MS,
    };
    clearTimeout(S.modeNoteTimer);
    S.modeNoteTimer = setTimeout(renderModebar, MODE_NOTE_MS + 100);
    applyMode();
    const target = focusEl || $("mode-note");
    if (key === PAIR && target) target.focus();
  }
  // Başqa cihaz və ya vərəq online aləti dəyişib.
  function remoteOnline(key) {
    if (!pickPair(key) || key === S.online) return;
    S.online = key;
    try { localStorage.setItem(ONLINE_KEY, key); } catch { /* yaddaş bağlıdır */ }
    applyMode();
  }

  // ---------- status ----------
  function renderStatus() {
    const L = S.latest;
    if (!L) return;
    const ageMin = (Date.now() - new Date(L.generated_utc).getTime()) / 60000;
    const m = MODE();
    let dot = "dot", text;
    if (m !== "online") {
      // Offline alətin analizi təbii olaraq köhnəlir: xəbərdarlıq yox, sadəcə vaxtı.
      if (m === "watch") dot = "dot dot--late";
      text = [m === "watch" ? "İzləmədə. " : "Offline. ", "Son analiz ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    } else if (!marketOpen()) {
      text = [`${closedText()} `, "Son analiz ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    } else if (ageMin > 60) {
      dot = "dot dot--late";
      text = ["Analiz köhnədir. ", "Son analiz ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    } else {
      dot = "dot dot--open";
      text = ["Bazar açıqdır. ", "Yeniləndi ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    }
    fill($("status"), h("span", { class: dot, "aria-hidden": "true" }), text);
  }

  // ---------- hero ----------
  function renderHero() {
    const L = S.latest;
    renderPrice();
    const v = $("verdict");
    v.textContent = L.bias.label;
    v.className = "verdict__label " + tone(L.bias.score);
    fill($("bias-scale"), scaleBar(L.bias.score, { lg: true, labels: true }));
    $("bias-scale").setAttribute("aria-label", `Ümumi bal ${signed(L.bias.score)} (−100 ilə +100 arası)`);

    const f = L.fundamental;
    // Fundamental bal yoxdursa (data alınmayıb və ya alət üçün hesablanmır), ümumi bal yalnız texnikidir.
    const fund = isNum(f.score);
    const parts = [
      h("div", {}, h("dt", {}, "Ümumi bal"), h("dd", { class: tone(L.bias.score) }, signed(L.bias.score))),
      h("div", {}, h("dt", {}, `Texniki, ${fund ? Math.round(L.blend.technical * 100) : 100}% pay`),
        h("dd", {}, signed(L.technical.score), h("small", {}, `uyğunluq ${pct(L.technical.alignment)}`))),
      h("div", {}, h("dt", {}, fund ? `Fundamental, ${Math.round(L.blend.fundamental * 100)}% pay` : "Fundamental"),
        h("dd", {}, fund ? signed(f.score) : "—", h("small", {}, fund ? f.label : f.note ? (f.label || "hesablanmır").toLowerCase() : "data yoxdur"))),
    ];
    fill($("verdict-parts"), parts);

    const risk = $("event-risk");
    risk.hidden = !f.event_risk;
    risk.textContent = f.event_risk || "";
  }

  // ---------- canlı qiymət ----------
  // Son bar bu qədər köhnədirsə canlı sayılmır (izləmədə sorğular seyrəkdir, ona görə hədd böyükdür).
  function liveFresh() {
    const b = S.liveBars;
    const max = MODE() === "watch" ? WATCH_MS / 1000 + 5 * 60 : closedNow() ? SHUT_MS / 1000 + 5 * 60 : 15 * 60;
    return Boolean(b && b.t.length && Date.now() / 1000 - b.t[b.t.length - 1] < max);
  }
  const livePrice = () => (liveFresh() ? S.liveBars.c[S.liveBars.c.length - 1] : null);
  const curPrice = () => livePrice() ?? S.latest.price;
  const priceLabel = () => (livePrice() === null ? "Analiz anında qiymət" : closedNow() ? "Son məlum qiymət" : "Qiymət indi");
  function liveNote() {
    const L = S.latest;
    const m = MODE();
    if (m === "offline") return "Alət offline-dır: canlı qiymət gəlmir.";
    if (m === "watch" ? closedNow() : !marketOpen()) return "Bazar bağlıdır."; // adı və açılış vaxtı status sətrindədir
    const r = S.live && !S.live.ok ? S.live.reason : null;
    if (r === "budget") return "Canlı yenilənmə bu gün üçün dayandırılıb: günlük sorğu limitinin qalanı analizlərə saxlanılır.";
    if (r === "no_key") return "Canlı qiymət qoşulmayıb.";
    if (r || S.live === false) return "Canlı qiymət müvəqqəti alınmadı, bir az sonra yenidən yoxlanacaq.";
    if (m === "watch") return "İzləmə rejimi: qiymət 15 dəqiqədən bir yenilənir.";
    return "";
  }
  function renderPrice() {
    const L = S.latest;
    const live = livePrice();
    $("ingot-price").textContent = px(curPrice());
    const at = `${px(L.price)} (${when(L.generated_utc)})`;
    if (live !== null) {
      const t = S.liveBars.t[S.liveBars.t.length - 1] + 60;
      const every = MODE() === "watch" ? " (izləmə rejimi: 15 dəqiqədən bir yenilənir)" : "";
      $("price-text").textContent = closedNow() ? `Bazar bağlıdır, göstərilən son məlum qiymətdir. Analiz anında: ${at}, yerli vaxtla.`
        : `Canlı qiymət, ${fmtDate(new Date(t * 1000)).split(", ")[1]} yerli vaxtla${every}. Analiz anında: ${at}.`;
    } else {
      $("price-text").textContent = `Analiz anındakı qiymət: ${at}, yerli vaxtla. ${liveNote()}`.trim();
    }
  }
  // Bazar bağlıdır, amma analiz bağlanışdan əvvəl edilib: əməliyyatların nəticəsi köhnə qiymətlə
  // hesablanmasın deyə son qiymət yarım saatdan bir soruşulur. Analiz bu bağlanışda edilibsə, lazım deyil.
  function lastPriceDue() {
    const L = S.latest;
    const same = !L.market_open && Date.now() - Date.parse(L.generated_utc) < 80 * 3.6e6;
    return closedNow() && !same && Date.now() - S.liveAt >= SHUT_MS;
  }
  async function pollLive() {
    if (document.hidden || !S.latest) return;
    const m = MODE();
    if (m === "offline" || (m === "online" && !marketOpen() && !lastPriceDue())) return;
    // İzləmədə: həftə sonu və bayramda sorğu yoxdur; vərəqə qayıdanda da 15 dəqiqədən tez soruşulmur.
    if (m === "watch" && (closedNow() || Date.now() - S.liveAt < WATCH_MS - 30 * 1000)) return;
    S.liveAt = Date.now();
    try {
      const r = await fetch(`api/live?pair=${PAIR}`);
      if (!r.ok) throw new Error(`api/live: ${r.status}`);
      const b = await r.json();
      // Cavab başqa alətə aiddirsə və ya qiymət alətin aralığından kənardadırsa, göstərilmir.
      if (b.pair !== PAIR) throw new Error(`api/live: ${PAIR} gözlənilirdi, ${b.pair} gəldi`);
      if (b.ok && b.bars && b.bars.c && b.bars.c.length && !b.bars.c.every(inRange)) throw new Error("api/live: qiymət aralıqdan kənardadır");
      S.live = b;
      if (b.ok && b.bars && b.bars.t.length) S.liveBars = b.bars;
    } catch (err) {
      S.live = false;
      console.warn(err);
    }
    applyLive();
  }
  function applyLive() {
    if (!S.latest) return;
    renderPrice();
    liveChart();
    renderIdeasLive();
    renderTrade();
  }
  // Sorğu tezliyi rejimdən asılıdır: online 30 saniyə, izləmə 15 dəqiqə, offline heç.
  function scheduleLive() {
    clearInterval(S.liveTimer);
    S.liveTimer = null;
    const m = MODE();
    if (!S.latest || m === "offline") return;
    S.liveAt = 0;
    pollLive();
    S.liveTimer = setInterval(pollLive, m === "watch" ? 60 * 1000 : LIVE_MS); // izləmədə pollLive özü 15 dəqiqəni gözləyir
  }
  function startLive() {
    if (!S.liveTimer) scheduleLive();
  }

  // ---------- analiz düyməsi ----------
  // Bot özü analiz etmir: düymə saytın serveri (api/analyze) vasitəsilə GitHub-da analizi başladır.
  // Kod yalnız bu brauzerdə saxlanır və yalnız saytın öz serverinə göndərilir.
  const CODE_KEY = "goldbt.code";
  const RUN_POLL_MS = 15 * 1000;
  const RUN_TIMEOUT_MS = 12 * 60 * 1000;
  const RUN_NOTE_MS = 10 * 60 * 1000;
  const NOT_CONFIGURED = "Düymə hələ qoşulmayıb: GitHub-da GH_DISPATCH_TOKEN və ANALYZE_CODE secret-ləri əlavə olunmalıdır.";
  S.run = { phase: "idle" }; // idle | asking | sending | running
  S.runConfigured = null;    // null: hələ bilinmir
  S.runTimers = [];
  const LOCKED = "Çox sayda yanlış kod yazılıb. 10 dəqiqə sonra yenidən cəhd edin.";
  const getCode = () => { try { return localStorage.getItem(CODE_KEY) || ""; } catch { return ""; } };
  const setCode = (c) => { try { if (c) localStorage.setItem(CODE_KEY, c); else localStorage.removeItem(CODE_KEY); } catch { /* yaddaş bağlıdır */ } };
  function elapsed(ms) {
    const s = Math.max(0, Math.round(ms / 1000));
    return s < 60 ? `${s} san` : `${Math.floor(s / 60)} dəq ${s % 60} san`;
  }
  function renderRun() {
    if (S.run.until && Date.now() > S.run.until) S.run = { phase: "idle" };
    const R = S.run;
    const L = S.latest;
    const busy = R.phase === "sending" || R.phase === "running";
    // Offline alət üçün analiz başladılmır: əvvəlcə online edilməlidir (izləmədə plan yoxlaması üçün olar).
    const off = S.online !== null && MODE() === "offline";
    const btn = $("run-btn");
    btn.disabled = busy || S.runConfigured === false || off;
    btn.textContent = R.phase === "running" ? "Analiz gedir…" : R.phase === "sending" ? "Başladılır…" : "Yeni analiz et";
    $("run-code").hidden = R.phase !== "asking";
    let msg = R.msg || "";
    if (R.phase === "running" && R.pair !== PAIR) {
      // Analizlər növbə ilə gedir: başqa alətin analizi bitməmiş bu alət üçün başlamaq olmur.
      msg = `${pairName(R.pair)} analizi gedir: ${elapsed(Date.now() - R.since)} keçib. Bitəndən sonra ${INST.symbol || INST.name} üçün başlada bilərsiniz.`;
    } else if (R.phase === "running") {
      msg = `Analiz gedir: ${elapsed(Date.now() - R.since)} keçib. Adətən 2–3 dəqiqə çəkir, hazır olanda səhifə özü yenilənəcək.`;
    } else if (!msg && off) {
      msg = `${INST.symbol || INST.name} offline-dır: yeni analiz yalnız online alət üçün başladılır. Səhifənin yuxarısındakı "Online et" düyməsini basın.`;
    } else if (!msg && R.phase === "asking") {
      msg = "Analiz kodunu yazın.";
    } else if (!msg && S.runConfigured === false) {
      msg = NOT_CONFIGURED;
    } else if (!msg && L) {
      msg = `Son analiz ${ago(L.generated_utc)} (${when(L.generated_utc)}). Bot özü analiz etmir: yeni qiymətlərlə yeniləmək üçün düyməyə basın.`;
    } else if (!msg && S.noData) {
      msg = `${INST.symbol || INST.name} üçün hələ analiz yoxdur. İlk analizi başlatmaq üçün düyməyə basın: 2–3 dəqiqə çəkir.`;
    }
    const text = $("run-text");
    text.textContent = msg;
    text.classList.toggle("is-bad", Boolean(R.bad));
    text.classList.toggle("is-ok", Boolean(R.good));
  }
  function stopRunTimers() {
    for (const t of S.runTimers) clearInterval(t);
    S.runTimers = [];
  }
  function runNote(msg, bad = true) {
    stopRunTimers();
    S.run = { phase: "idle", msg, bad, good: !bad, until: Date.now() + RUN_NOTE_MS };
    renderRun();
  }
  function watchRun(since, pair = PAIR) {
    stopRunTimers();
    S.run = { phase: "running", since, pair: pair || PAIR, base: S.latest ? S.latest.generated_utc : null };
    renderRun();
    S.runTimers = [setInterval(renderRun, 1000), setInterval(checkRun, RUN_POLL_MS)];
  }
  async function checkRun() {
    const R = S.run;
    if (R.phase !== "running") return stopRunTimers();
    if (R.pair !== PAIR) return checkOtherRun(R);
    await load(false);
    if (S.run !== R) return;
    const L = S.latest;
    const t = L ? Date.parse(L.generated_utc) : NaN;
    if (t > (R.base ? Date.parse(R.base) : -Infinity) && t >= R.since - 3 * 60000) {
      return runNote(`Yeni analiz hazırdır (${when(L.generated_utc)}). Qrafik, ideyalar və bal yeniləndi.`, false);
    }
    try {
      const st = await getJSON("api/analyze");
      const run = st.run;
      if (S.run === R && st.ok && run && run.status === "completed" && run.conclusion !== "success"
          && (!run.pair || run.pair === PAIR) && Date.parse(run.created) >= R.since - 60000) {
        return runNote("Analiz xəta ilə bitdi, sayt yenilənmədi. Bir az sonra yenidən basın; təkrarlansa, GitHub-da Actions bölməsindəki loga baxın.");
      }
    } catch { /* növbəti yoxlamada */ }
    if (S.run === R && Date.now() - R.since > RUN_TIMEOUT_MS) {
      runNote("Analiz gözləniləndən uzun çəkir. Bir neçə dəqiqə sonra səhifəni yeniləyin.");
    }
  }
  // Başqa alətin analizi gedir: bu səhifənin datası dəyişmir, yalnız onun bitdiyi gözlənilir.
  async function checkOtherRun(R) {
    try {
      const st = await getJSON("api/analyze");
      const run = st.run;
      if (S.run !== R || !st.ok || !run) return;
      if (!st.running || Date.parse(run.created) < R.since - 60000 || run.pair !== R.pair) {
        return runNote(`${pairName(R.pair)} analizi bitdi. İndi ${INST.symbol || INST.name} üçün analiz başlada bilərsiniz.`, false);
      }
    } catch { /* növbəti yoxlamada */ }
    if (S.run === R && Date.now() - R.since > RUN_TIMEOUT_MS) runNote("Analiz gözləniləndən uzun çəkir. Bir neçə dəqiqə sonra yenidən basın.");
  }
  // GitHub-ın status koduna görə tokendə nəyin düzəldilməli olduğu.
  function tokenMessage(code) {
    if (code === 403) {
      return "GitHub tokeninin analizi başlatmağa icazəsi yoxdur (403). Token ayarlarında Repository permissions → Actions: Read and write seçib yadda saxlayın, sonra yenidən basın.";
    }
    if (code === 404) {
      return "GitHub tokeni GoldBT repozitoriyasını görmür (404). Token ayarlarında Repository access → Only select repositories → GoldBT seçin və Actions: Read and write verin, sonra yenidən basın.";
    }
    if (code === 401) {
      return "GitHub tokeni etibarsızdır və ya müddəti bitib (401). Yeni token yaradıb GH_DISPATCH_TOKEN secret-ini yeniləyin.";
    }
    return "GitHub tokeni işləmir: müddəti bitib və ya icazəsi çatmır. GH_DISPATCH_TOKEN secret-ini yeniləyin.";
  }
  async function startRun(code) {
    S.run = { phase: "sending" };
    renderRun();
    let b;
    try {
      const r = await fetch("api/analyze", {
        method: "POST", cache: "no-store",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code, pair: PAIR }),
      });
      b = await r.json();
    } catch {
      return runNote("Saytın serveri cavab vermədi. İnterneti yoxlayıb bir az sonra yenidən basın.");
    }
    if (b.ok) {
      setCode(code);
      syncSoon();
      return watchRun(Date.now(), b.pair);
    }
    if (b.reason === "bad_code") {
      setCode("");
      renderSync();
      S.run = { phase: "asking", msg: "Kod yanlışdır. Yenidən yazın.", bad: true };
      renderRun();
      $("run-code-input").select();
      return;
    }
    if (b.reason !== "not_configured" && b.reason !== "locked") { setCode(code); syncSoon(); } // kod düzdür, səbəb başqadır
    switch (b.reason) {
      case "locked":
        return runNote(LOCKED);
      case "running":
        return watchRun(Date.parse(b.started) || Date.now(), b.pair);
      case "cooldown":
        return runNote(`Son analiz təzə başlayıb. ${Math.max(1, Math.ceil(b.retry_after / 60))} dəqiqə sonra yenidən basın.`);
      case "daily_limit":
        return runNote(`Bu gün üçün ${b.limit} analiz limiti dolub. UTC ilə yeni gün başlayanda yenidən basa bilərsiniz.`);
      case "not_configured":
        S.runConfigured = false;
        return runNote(NOT_CONFIGURED);
      case "token":
        return runNote(tokenMessage(b.gh_status));
      default:
        return runNote("Analiz başladılmadı: GitHub cavab vermədi. Bir az sonra yenidən basın.");
    }
  }
  async function refreshRunState() {
    try {
      const st = await getJSON("api/analyze");
      S.runConfigured = st.configured !== false;
      if (st.ok && st.running && st.run && S.run.phase === "idle") return watchRun(Date.parse(st.run.created) || Date.now(), st.run.pair);
      if (!st.ok && st.reason === "token" && S.run.phase === "idle") {
        return runNote(tokenMessage(st.gh_status));
      }
    } catch { /* funksiya yoxdur (məs. lokal baxış) */ }
    renderRun();
  }
  function bindRun() {
    $("run-btn").addEventListener("click", () => {
      if (MODE() === "offline") return;
      const code = getCode();
      if (code) return startRun(code);
      S.run = { phase: "asking" };
      renderRun();
      $("run-code-input").focus();
    });
    $("run-code").addEventListener("submit", (e) => {
      e.preventDefault();
      const code = $("run-code-input").value.trim();
      if (code) startRun(code);
    });
    $("run-code-cancel").addEventListener("click", () => {
      S.run = { phase: "idle" };
      renderRun();
      $("run-btn").focus();
    });
  }

  // ---------- horizons ----------
  function renderHorizons() {
    fill($("horizons"), S.latest.horizons.map((hz) =>
      h("article", { class: "horizon" },
        h("h3", { class: "horizon__name" }, hz.name),
        h("p", { class: "horizon__tfs" }, hz.tfs.join(", ")),
        h("p", { class: "horizon__label " + tone(hz.score) }, hz.label, h("span", { class: "num" }, signed(hz.score))),
        scaleBar(hz.score),
        h("p", { class: "horizon__align" }, `Uyğunluq ${pct(hz.alignment)}`))));
  }

  // ---------- TF seçimi ----------
  const tfData = (tf) => S.latest.timeframes.find((t) => t.tf === tf);
  function setTF(tf, { scroll = false } = {}) {
    if (!S.candles || !S.candles[tf]) return;
    S.tf = tf;
    const url = new URL(location.href);
    url.searchParams.set("tf", tf);
    history.replaceState(null, "", url);
    renderTabs();
    renderTable();
    renderChart();
    renderView();
    renderDetail();
    renderChartIdeas();
    if (scroll) setPanel("qrafik");
  }

  function setView(view) {
    S.view = view;
    try { localStorage.setItem("goldbt.chart", view); } catch { /* yaddaş bağlıdır */ }
    prefsChanged();
    renderView();
    // Gizli ikən qurulmuş qrafik görünəndə ölçüsünü alır; son barlara yenidən fokuslanırıq.
    if (view === "bot") requestAnimationFrame(renderChart);
  }
  function tvTimezone() {
    let tz = "Etc/UTC";
    try { tz = Intl.DateTimeFormat().resolvedOptions().timeZone || tz; } catch { /* köhnə brauzer */ }
    // TradingView siyahısında Bakı yoxdur; Dubay eyni saat qurşağıdır (UTC+4, yay vaxtı yoxdur).
    return tz === "Asia/Baku" ? "Asia/Dubai" : tz;
  }
  function renderLive() {
    const key = `${S.tf}`;
    const box = $("tv");
    if (S.tvKey === key && box.childElementCount) return;
    S.tvKey = key;
    const wrap = h("div", { class: "tradingview-widget-container", style: "height:100%;width:100%" },
      h("div", { class: "tradingview-widget-container__widget", style: "height:100%;width:100%" }));
    const sc = document.createElement("script");
    sc.src = "https://s3.tradingview.com/external-embedding/embed-widget-advanced-chart.js";
    sc.async = true;
    sc.text = JSON.stringify({
      autosize: true, symbol: INST.tradingview, interval: TV_INTERVAL[S.tf] || "60", timezone: tvTimezone(),
      theme: "dark", style: "1", locale: "tr", backgroundColor: C.ledger, gridColor: "rgba(42, 58, 99, 0.45)",
      allow_symbol_change: false, hide_side_toolbar: true, calendar: false, save_image: false,
      support_host: "https://www.tradingview.com",
    });
    wrap.append(sc);
    fill(box, wrap);
  }
  function renderView() {
    const tv = S.view === "tv";
    fill($("view-tabs"), [["bot", "Botun qrafiki"], ["tv", "TradingView"]].map(([v, label]) =>
      h("button", { type: "button", class: "tab", "aria-pressed": String(S.view === v), onclick: () => setView(v) }, label)));
    $("tv").hidden = !tv;
    $("chart").hidden = tv;
    $("chart-legend").hidden = tv;
    $("chart-key").hidden = tv;
    $("tv-note").hidden = !tv;
    renderTradeView();
    if (tv) renderLive();
  }

  function renderTabs() {
    fill($("tf-tabs"), S.latest.timeframes.filter((t) => S.candles[t.tf]).map((t) =>
      h("button", { type: "button", class: "tab", "aria-pressed": String(t.tf === S.tf), onclick: () => setTF(t.tf) }, t.tf)));
  }

  function renderTable() {
    const body = $("tf-table").tBodies[0];
    fill(body, S.latest.timeframes.map((t) => {
      const m = t.metrics || {};
      const tr = h("tr", { class: t.tf === S.tf ? "is-current" : null, onclick: () => setTF(t.tf) },
        h("td", {}, h("button", { type: "button", class: "tfbtn", "aria-label": `${t.tf} qrafikini göstər`, onclick: (e) => { e.stopPropagation(); setTF(t.tf); } }, t.tf)),
        h("td", {}, t.ok
          ? h("span", { class: "score", title: t.label }, mini(t.score, 100), h("b", { class: tone(t.score) }, signed(t.score)))
          : h("span", { class: "muted" }, "data azdır")),
        h("td", {}, isNum(m.rsi) ? Math.round(m.rsi) : "—"),
        h("td", {}, isNum(m.adx) ? Math.round(m.adx) : "—"),
        h("td", {}, isNum(m.atr_pct) ? m.atr_pct.toFixed(2) : "—"));
      return tr;
    }));
  }

  // ---------- qrafik ----------
  // Qatlar: göstəricilər və botun çizgiləri ayrıca açılıb-bağlanır, seçim bu brauzerdə yadda qalır.
  const LAYERS_KEY = "goldbt.layers";
  const LAYER_DEFAULT = { ema20: true, ema50: true, ema200: true, st: false, rsi: true, levels: true, idea: true };
  S.layers = { ...LAYER_DEFAULT };
  try {
    const saved = JSON.parse(localStorage.getItem(LAYERS_KEY) || "{}");
    for (const k of Object.keys(LAYER_DEFAULT)) if (typeof saved[k] === "boolean") S.layers[k] = saved[k];
  } catch { /* yaddaş bağlıdır və ya pozulub */ }
  const IND = ["ema20", "ema50", "ema200", "st_up", "st_dn"];
  const LAYER_OF = { ema20: "ema20", ema50: "ema50", ema200: "ema200", st_up: "st", st_dn: "st" };
  const alpha = (hex, a) => `rgba(${parseInt(hex.slice(1, 3), 16)},${parseInt(hex.slice(3, 5), 16)},${parseInt(hex.slice(5, 7), 16)},${a})`;
  const FONT = "500 11px Archivo, sans-serif";

  const tzShift = (t) => t - new Date(t * 1000).getTimezoneOffset() * 60;
  function chartBase(el, extra = {}, { session = false } = {}) {
    const hair = { color: "rgba(148,160,186,0.4)", width: 1, style: LC.LineStyle.Dashed, labelBackgroundColor: C.rule };
    return LC.createChart(el, {
      autoSize: true,
      layout: { background: { type: LC.ColorType.Solid, color: C.ledger }, textColor: C.pewter, fontFamily: "Archivo, sans-serif", fontSize: 12 },
      grid: { vertLines: { visible: false }, horzLines: { color: "rgba(42,58,99,0.55)" } },
      rightPriceScale: { borderVisible: false, scaleMargins: { top: 0.08, bottom: 0.06 } },
      timeScale: {
        borderVisible: false, rightOffset: 6,
        tickMarkFormatter: (t, type) => {
          const d = new Date(t * 1000);
          if (type === 0) return String(d.getUTCFullYear());
          if (type === 1) return MON[d.getUTCMonth()];
          // Bazar günü axşamkı sessiya bazar ertəsinin ticarət günüdür (D1 şamı kimi).
          if (type === 2 && session && INTRADAY.has(S.tf) && d.getUTCDay() === 0) d.setUTCDate(d.getUTCDate() + 1);
          if (type === 2) return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`;
          return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`;
        },
      },
      crosshair: { mode: LC.CrosshairMode.Normal, vertLine: hair, horzLine: hair },
      localization: {
        // Vaxtlar artıq yerli saata sürüşdürülüb, ona görə UTC kimi oxunur.
        timeFormatter: (t) => fmtDate(new Date(t * 1000), true),
      },
      ...extra,
    });
  }

  // Botun çizgiləri şamların arxasında çəkilir (səviyyə zonaları, ideyanın qutusu), yazıları isə üstdə.
  // Qiymət şkalasında yalnız cari qiymət və sizin əməliyyatınız qalır: etiketlər bir-birinin üstünə yığılmır.
  class Overlay {
    constructor() {
      this.levels = [];
      this.ideas = [];
      this.trade = null;
      this.req = null;
      this.views = [
        { zOrder: () => "bottom", renderer: () => ({ draw: (t) => t.useMediaCoordinateSpace((s) => this.drawBack(s)) }) },
        { zOrder: () => "top", renderer: () => ({ draw: (t) => t.useMediaCoordinateSpace((s) => this.drawText(s)) }) },
      ];
    }
    attached({ chart, series, requestUpdate }) { this.chart = chart; this.series = series; this.req = requestUpdate; }
    detached() { this.req = null; }
    paneViews() { return this.views; }
    set(levels, ideas) { this.levels = levels; this.ideas = ideas; this.redraw(); }
    setTrade(g) { this.trade = g; this.redraw(); }
    redraw() { if (this.req) this.req(); }
    y(price) { const v = this.series.priceToCoordinate(price); return v === null ? null : v; }
    ideaX(it) {
      const ts = this.chart.timeScale();
      const x = ts.logicalToCoordinate(it.from);
      const next = ts.logicalToCoordinate(it.from + 1);
      const half = x === null || next === null ? 3 : (next - x) / 2;
      return x === null ? 0 : Math.max(0, x - half);
    }
    zones(it) {
      // Satış: yuxarıda SL (risk), ortada giriş aralığı, aşağıda TP (hədəf). Alış: əksinə.
      const nearSL = it.long ? it.el : it.eh;
      const nearTP = it.long ? it.eh : it.el;
      return { risk: [nearSL, it.sl], entry: [it.el, it.eh], reward: [nearTP, it.tp2] };
    }
    drawBack({ context: ctx, mediaSize: { width, height } }) {
      if (S.layers.levels) {
        for (const lv of this.levels) {
          const yc = this.y(lv.price);
          if (yc === null) continue;
          const y1 = this.y(lv.price + lv.half), y2 = this.y(lv.price - lv.half);
          const hgt = Math.max(3, Math.abs(y2 - y1));
          ctx.fillStyle = alpha(lv.color, 0.11);
          ctx.fillRect(0, yc - hgt / 2, width, hgt);
          ctx.fillStyle = alpha(lv.color, 0.5);
          ctx.fillRect(0, Math.round(yc) - 0.5, width, 1);
        }
      }
      if (this.trade) this.tradeBack(ctx);
      if (!S.layers.idea) return;
      for (const it of this.ideas) {
        const x0 = this.ideaX(it);
        const z = this.zones(it);
        const band = ([a, b], fill) => {
          const ya = this.y(a), yb = this.y(b);
          if (ya === null || yb === null) return;
          ctx.fillStyle = fill;
          ctx.fillRect(x0, Math.min(ya, yb), width - x0, Math.max(1, Math.abs(yb - ya)));
        };
        band(z.risk, alpha(C.sell, 0.15));
        band(z.reward, alpha(C.buy, 0.12));
        band(z.entry, alpha(C.parchment, 0.12));
        const rule = (price, color, w, dash) => {
          const y = this.y(price);
          if (y === null) return;
          ctx.save();
          ctx.strokeStyle = color;
          ctx.lineWidth = w;
          ctx.setLineDash(dash || []);
          ctx.beginPath();
          ctx.moveTo(x0, Math.round(y) + (w % 2 ? 0.5 : 0));
          ctx.lineTo(width, Math.round(y) + (w % 2 ? 0.5 : 0));
          ctx.stroke();
          ctx.restore();
        };
        rule(it.sl, C.sell, 2);
        rule(it.tp1, C.buy, 1, [4, 3]);
        rule(it.tp2, C.buy, 2);
        // Qutunun sol kənarı: ideyanın verildiyi an (analiz vaxtı).
        const ys = [it.sl, it.tp2].map((p) => this.y(p)).filter((v) => v !== null);
        if (ys.length === 2) {
          const top = Math.max(0, Math.min(...ys)), bottom = Math.min(height, Math.max(...ys));
          ctx.fillStyle = alpha(C.parchment, 0.4);
          ctx.fillRect(Math.round(x0), top, 1, Math.max(0, bottom - top));
        }
      }
    }
    drawText({ context: ctx, mediaSize: { width, height } }) {
      ctx.font = FONT;
      ctx.textBaseline = "middle";
      const narrow = width < 480;
      const plan = this.trade ? this.tradePlan(ctx, height) : null;
      if (S.layers.levels && this.levels.length) {
        let tags = this.levels.map((lv) => ({ y: this.y(lv.price), color: lv.color,
          text: `${narrow ? lv.short : lv.name} ${px(lv.price)}` })).filter((x) => x.y !== null);
        // Əməliyyat göstərilərkən ekrandan kənardakı səviyyə kənarda oxla göstərilir (yoxsa itərdi).
        if (plan) {
          for (const g of tags) {
            if (g.y < 0) { g.y = 0; g.text += " ↑"; } else if (g.y > height) { g.y = height; g.text += " ↓"; }
          }
        } else tags = tags.filter((x) => x.y > -8 && x.y < height + 8);
        // Planın sütunu ilə yan-yana düşürsə (dar ekran), hamısı bir sütun kimi aralanır.
        const lw = Math.max(0, ...tags.map((g) => ctx.measureText(g.text).width + 10));
        if (plan && plan.tags.length && 52 + lw + 4 > plan.left) spread([...tags, ...plan.tags], 18, 10, height - 10);
        else spread(tags, 18, 10, height - 10);
        // Aşağı sol küncdə qrafik kitabxanasının loqosu var: oradakı yazı loqonun sağına keçir.
        for (const g of tags) tag(ctx, g.text, g.y > height - 40 ? 52 : 6, g.y, g.color, "left");
      }
      if (plan) this.tradeTop(ctx, width, height, narrow, plan);
      if (!S.layers.idea) return;
      for (const it of this.ideas) {
        // Yazılar xəttin ideya qutusunun içinə baxan tərəfindədir; ekrandan çıxan səviyyə kənarda oxla göstərilir.
        const inward = (price, toward) => (toward > price ? -1 : 1);
        const mid = (it.el + it.eh) / 2;
        const rows = [
          { p: it.sl, text: "SL", color: C.sell, dir: inward(it.sl, mid) },
          { p: mid, text: narrow ? "Giriş" : `Giriş ${px(it.el)}–${px(it.eh)}`, color: C.parchment, dir: 0, plain: true },
          { p: it.tp1, text: "TP1", color: C.buy, dir: inward(it.tp1, mid) },
          { p: it.tp2, text: "TP2", color: C.buy, dir: inward(it.tp2, mid) },
        ];
        const tags = [];
        for (const r of rows) {
          let y = this.y(r.p);
          if (y === null) continue;
          let arrow = "";
          if (y < 0) { arrow = " ↑"; y = 0; } else if (y > height) { arrow = " ↓"; y = height; }
          tags.push({ y: y - r.dir * 11, color: r.color, text: r.plain ? r.text + arrow : `${r.text} ${px(r.p)}${arrow}` });
        }
        spread(tags, 18, 10, height - 10);
        for (const g of tags) tag(ctx, g.text, width - 6, g.y, g.color, "right");
      }
    }
    // Bağlanmış əməliyyat (tarixçədən): giriş şamından çıxış şamına qədər.
    tradeBox(g) {
      const ts = this.chart.timeScale();
      const xa = ts.logicalToCoordinate(g.i0 ?? g.i1), xb = ts.logicalToCoordinate(g.i1), xn = ts.logicalToCoordinate(g.i1 + 1);
      if (xa === null || xb === null) return null;
      const half = xn === null ? 3 : Math.max(1.5, (xn - xb) / 2);
      return { xa, xb, x0: xa - half, x1: xb + half };
    }
    // Şamların arxasında: planın sahəsi. Qırmızı girişdən SL-ə, yaşıl girişdən TP-yə, ağ xətt giriş səviyyəsidir.
    tradeBack(ctx) {
      const g = this.trade;
      const b = this.tradeBox(g);
      const ye = this.y(g.entry);
      if (!b || g.i0 === null || ye === null) return;
      const w = Math.max(2, b.x1 - b.x0);
      const edge = (p, color) => {
        const yp = this.y(p);
        if (yp === null) return null;
        ctx.fillStyle = alpha(color, 0.75);
        ctx.fillRect(b.x0, Math.round(yp) - 0.5, w, 1);
        return yp;
      };
      const zone = (p, color, a) => {
        const yp = edge(p, color);
        if (yp === null) return;
        ctx.fillStyle = alpha(color, a);
        ctx.fillRect(b.x0, Math.min(ye, yp), w, Math.max(1, Math.abs(yp - ye)));
      };
      // Stop sonradan mənfəət tərəfinə çəkilibsə, risk sahəsi yoxdur: yalnız SL xətti qalır.
      if (g.risky) zone(g.sl, C.sell, 0.13); else edge(g.sl, C.sell);
      zone(g.tp, C.buy, 0.11);
      ctx.fillStyle = alpha(C.parchment, 0.6);
      ctx.fillRect(b.x0, Math.round(ye) - 0.5, w, 1);
    }
    // Şamların üstündə: giriş (ağ) və çıxış (nəticənin rəngi) nöqtələri, aralarında qırıq xətt.
    // Planın rəqəmləri sahənin solunda bir sütundadır, nəticə çıxış nöqtəsinin yanında.
    // Planın rəqəmləri (TP, giriş, SL): sahənin solunda sağa düzlənmiş sütun. Yerləri drawText-də aralanır.
    tradePlan(ctx, height) {
      const g = this.trade;
      const b = this.tradeBox(g);
      if (!b) return null;
      const tags = [
        { p: g.tp, text: `TP ${px(g.tp)}`, color: C.buy },
        { p: g.entry, text: `Giriş ${px(g.entry)}`, color: C.parchment },
        { p: g.sl, text: `SL ${px(g.sl)}`, color: C.sell },
      ].map((r) => ({ ...r, y: this.y(r.p) })).filter((r) => r.y !== null && r.y > -8 && r.y < height + 8);
      const tw = Math.max(0, ...tags.map((r) => ctx.measureText(r.text).width + 10));
      const xr = Math.max(b.x0 - 8, tw + 4);
      spread(tags, 18, 10, height - 10);
      return { b, tags, xr, left: xr - tw };
    }
    tradeTop(ctx, width, height, narrow, plan) {
      const g = this.trade;
      const b = plan.b;
      const ye = g.i0 === null ? null : this.y(g.entry);
      const yx = this.y(g.exit);
      if (ye !== null && yx !== null) {
        ctx.save();
        ctx.strokeStyle = g.color;
        ctx.lineWidth = 1.5;
        ctx.setLineDash([5, 4]);
        ctx.beginPath();
        ctx.moveTo(b.xa, ye);
        ctx.lineTo(b.xb, yx);
        ctx.stroke();
        ctx.restore();
      }
      const dot = (x, y, color, r) => {
        ctx.beginPath();
        ctx.arc(x, y, r, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = C.vault;
        ctx.stroke();
      };
      if (ye !== null) dot(b.xa, ye, C.parchment, 4.5);
      if (yx !== null) dot(b.xb, yx, g.color, 5.5);
      for (const r of plan.tags) tag(ctx, r.text, plan.xr, r.y, r.color, "right");
      if (yx === null) return;
      const text = narrow ? `Çıxış ${signed(g.money, 2)}$` : `Çıxış ${px(g.exit)}, ${signed(g.money, 2)}$`;
      const right = b.xb + 12 + ctx.measureText(text).width + 10 <= width - 4;
      tag(ctx, text, right ? b.xb + 12 : b.xb - 12, Math.min(height - 10, Math.max(10, yx)), g.color, right ? "left" : "right");
    }
  }
  // Yazıları üst-üstə düşməsin deyə şaquli aralayır (yuxarıdan aşağı), sərhəddən çıxanları geri itələyir.
  function spread(items, gap, lo, hi) {
    items.sort((a, b) => a.y - b.y);
    for (let i = 0; i < items.length; i++) {
      items[i].y = Math.max(items[i].y, lo, i ? items[i - 1].y + gap : lo);
    }
    for (let i = items.length - 1; i >= 0; i--) {
      items[i].y = Math.min(items[i].y, i === items.length - 1 ? hi : items[i + 1].y - gap);
    }
  }
  function tag(ctx, text, x, y, color, align) {
    const w = ctx.measureText(text).width + 10;
    const left = align === "right" ? x - w : x;
    ctx.fillStyle = "rgba(16,27,51,0.86)";
    ctx.beginPath();
    if (ctx.roundRect) ctx.roundRect(left, y - 8, w, 16, 3); else ctx.rect(left, y - 8, w, 16);
    ctx.fill();
    ctx.fillStyle = color;
    ctx.fillText(text, left + 5, y + 0.5);
  }

  function ensureChart() {
    if (S.chart) return;
    S.chart = chartBase($("chart"), {}, { session: true });
    // RSI paneli şamlardan nazik xəttlə ayrılır; ölçü sabitdir (barmaqla sürüşdürəndə təsadüfən dəyişməsin).
    S.chart.applyOptions({ layout: { panes: { separatorColor: C.rule, separatorHoverColor: alpha(C.pewter, 0.15), enableResize: false } } });
    const line = (color, width, extra = {}) => S.chart.addSeries(LC.LineSeries, {
      color, lineWidth: width, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      priceFormat: priceFormat(),
      autoscaleInfoProvider: () => null, // miqyas şamlara görə qurulur
      ...extra,
    });
    // Ortalamalar şamların arxasındadır: şam həmişə oxunur.
    const step = { lineType: LC.LineType.WithSteps, lineStyle: LC.LineStyle.Solid };
    S.series = {
      ema200: line(alpha(C.ema200, 0.55), 2),
      ema50: line(alpha(C.ema50, 0.9), 1),
      ema20: line(alpha(C.ema20, 0.9), 1),
      st_up: line(alpha(C.buy, 0.8), 1, step),
      st_dn: line(alpha(C.sell, 0.8), 1, step),
    };
    S.series.candles = S.chart.addSeries(LC.CandlestickSeries, {
      upColor: C.buy, downColor: C.sell, wickUpColor: C.buy, wickDownColor: C.sell, borderVisible: false,
      priceLineVisible: false, lastValueVisible: false, priceFormat: priceFormat(),
      // Miqyas şamlara görə qurulur; əməliyyatınızın və ideyanın SL/TP1 xətləri də ekrana sığsın deyə daxil edilir.
      autoscaleInfoProvider: (orig) => {
        const r = orig();
        const ps = chartPrices();
        if (!r || !r.priceRange || !ps.length) return r;
        return { ...r, priceRange: {
          minValue: Math.min(r.priceRange.minValue, ...ps), maxValue: Math.max(r.priceRange.maxValue, ...ps) } };
      },
    });
    S.overlay = new Overlay();
    S.series.candles.attachPrimitive(S.overlay);
    S.chart.subscribeCrosshairMove((p) => {
      S.hover = p.time !== undefined && !!p.seriesData;
      if (!S.hover) { legendValues(S.lastVals); return; }
      const v = (k) => { const x = S.series[k] && p.seriesData.get(S.series[k]); return x && isNum(x.value) ? x.value : null; };
      legendValues({ ema20: v("ema20"), ema50: v("ema50"), ema200: v("ema200"), st: v("st_up") ?? v("st_dn"), stUp: v("st_up") !== null, rsi: v("rsi") });
    });
  }
  function chartPrices() {
    const ps = [...tradePrices()];
    if (S.layers.idea && S.overlay) for (const it of S.overlay.ideas) ps.push(it.sl, it.el, it.eh, it.tp1);
    return ps.filter(isNum);
  }
  function applyLayers() {
    if (!S.series) return;
    for (const k of IND) S.series[k].applyOptions({ visible: S.layers[LAYER_OF[k]] });
    syncRsi(false);
    S.overlay.redraw();
    // Miqyas yenidən hesablansın (ideyanın xətləri miqyasa daxildir).
    S.chart.priceScale("right").applyOptions({ autoScale: true });
  }
  function toggleLayer(k) {
    S.layers[k] = !S.layers[k];
    try { localStorage.setItem(LAYERS_KEY, JSON.stringify(S.layers)); } catch { /* yaddaş bağlıdır */ }
    prefsChanged();
    applyLayers();
    // RSI paneli yenicə yaradılıbsa, son dəyəri indi bəllidir.
    if (!S.hover) legendValues(S.lastVals);
    const b = $("chart-legend").querySelector(`[data-k="${k}"]`);
    if (b) b.setAttribute("aria-pressed", String(S.layers[k]));
  }

  // RSI 14 şamların altında ayrıca paneldədir (0–100). Qat bağlananda panel də silinir və şamlar yenə bütün yeri tutur.
  const RSI_N = 14;
  const rsiOf = (ag, al) => (al === 0 ? (ag === 0 ? 50 : 100) : 100 - 100 / (1 + ag / al));
  const hasRsi = (d) => !!(d && Array.isArray(d.rsi));
  // Formalaşan və canlı şamların RSI-ı son bağlanmış barın Wilder ortalamalarından davam etdirilir (serverdəki düsturla).
  function rsiTail(d, bars) {
    const out = [];
    if (!d.rsi_avg || !d.t.length) return out;
    let [ag, al] = d.rsi_avg;
    let prev = d.c[d.c.length - 1];
    const lastT = d.t[d.t.length - 1];
    for (const b of bars) {
      if (b.time <= lastT) continue;
      const ch = b.close - prev;
      ag = (ag * (RSI_N - 1) + Math.max(ch, 0)) / RSI_N;
      al = (al * (RSI_N - 1) + Math.max(-ch, 0)) / RSI_N;
      prev = b.close;
      out.push({ time: b.time, value: Math.round(rsiOf(ag, al) * 10) / 10 });
    }
    return out;
  }
  function syncRsi(fresh) {
    const d = S.candles && S.candles[S.tf];
    const want = S.layers.rsi && hasRsi(d);
    let made = false;
    if (want && !S.series.rsi) {
      const s = S.chart.addSeries(LC.LineSeries, {
        color: C.rsi, lineWidth: 2, priceLineVisible: false, lastValueVisible: true,
        crosshairMarkerRadius: 3, crosshairMarkerBorderColor: C.ledger, crosshairMarkerBackgroundColor: C.rsi,
        priceFormat: { type: "price", precision: 0, minMove: 1 },
        autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }),
      }, 1);
      // Şkalanın öz rəqəmləri (20, 40, 80…) gizlidir: dar paneldə 70/30 yazıları ilə üst-üstə düşürdü.
      // Şkalada yalnız 70, 30 və RSI-ın son dəyəri qalır.
      s.priceScale().applyOptions({ scaleMargins: { top: 0.1, bottom: 0.08 }, borderVisible: false, textColor: "rgba(0,0,0,0)" });
      // 70 və 30 həddləri şkalada öz rəngində yazılır, 50 orta xəttdir.
      const lvl = (price, color, style, label) => s.createPriceLine({
        price, color, lineWidth: 1, lineStyle: style, title: "",
        axisLabelVisible: label, axisLabelColor: C.ledger, axisLabelTextColor: color,
      });
      lvl(70, alpha(C.sell, 0.75), LC.LineStyle.Dashed, true);
      lvl(50, alpha(C.pewter, 0.3), LC.LineStyle.Dotted, false);
      lvl(30, alpha(C.buy, 0.75), LC.LineStyle.Dashed, true);
      // Panellərin nisbəti 3:1 — RSI qrafikin təxminən dörddə biridir (kitabxananın standartı onu çox sıxırdı).
      const panes = S.chart.panes();
      if (panes.length > 1) { panes[0].setStretchFactor(3); panes[1].setStretchFactor(1); }
      S.series.rsi = s;
      made = true;
    } else if (!want && S.series.rsi) {
      S.chart.removeSeries(S.series.rsi);
      S.series.rsi = null;
    }
    $("chart").classList.toggle("chart--rsi", !!S.series.rsi);
    if (!S.series.rsi || !(made || fresh)) return;
    const intraday = INTRADAY.has(S.tf);
    const tm = (t) => (intraday ? tzShift(t) : t);
    const pts = [];
    d.t.forEach((t, i) => { if (!marketShut(S.tf, t)) pts.push(isNum(d.rsi[i]) ? { time: tm(t), value: d.rsi[i] } : { time: tm(t) }); });
    for (const p of rsiTail(d, barsFor(S.tf))) pts.push({ time: tm(p.time), value: p.value });
    S.series.rsi.setData(pts);
    const last = pts.length ? pts[pts.length - 1] : null;
    S.lastVals.rsi = last && isNum(last.value) ? last.value : null;
  }

  // Twelve Data həftə sonu və bayramda da qiymət verir, amma bazar bağlıdır: barlar düz xətt kimi qrafikin yarısını tuturdu.
  // Gündaxili qrafikdə bazar bağlı olan barları göstərmirik: Nyu-York vaxtı ilə cümə 17:00-dan bazar 18:00-a qədər və bayramlar.
  const NY = (() => {
    try { return new Intl.DateTimeFormat("en-US", { timeZone: "America/New_York", weekday: "short", hour: "numeric", minute: "numeric", hourCycle: "h23" }); } catch { return null; }
  })();
  const WEEKDAY = { Sun: 0, Mon: 1, Tue: 2, Wed: 3, Thu: 4, Fri: 5, Sat: 6 };
  const shutCache = new Map();
  function nyWeekMinute(t) {
    const p = {};
    for (const x of NY.formatToParts(new Date(t * 1000))) p[x.type] = x.value;
    return WEEKDAY[p.weekday] * 1440 + (Number(p.hour) % 24) * 60 + Number(p.minute);
  }
  const shutAt = (m) => m >= 5 * 1440 + 17 * 60 || m < 18 * 60;
  // Bayram bağlanışları analizlə gəlir (latest.json: holidays, data/market_hours.py): [{ from, to, name }], UTC saniyə.
  let holidays = [];
  function setHolidays(list) {
    holidays = Array.isArray(list) ? list : [];
    shutCache.clear();
  }
  const holidayAt = (t) => holidays.find((x) => t >= x.from && t < x.to) || null;
  const closedAt = (t) => Boolean(NY) && (shutAt(nyWeekMinute(t)) || holidayAt(t) !== null);
  function marketShut(tf, t) {
    const p = PERIOD_S[tf];
    if (!NY || !p) return false;
    const key = `${p}:${t}`;
    if (!shutCache.has(key)) {
      if (shutCache.size > 5000) shutCache.clear();
      shutCache.set(key, closedAt(t) && closedAt(t + p - 60));
    }
    return shutCache.get(key);
  }

  // Bazar günü və şənbə dəqiqələri bazar ertəsinin, bayram axşamı isə növbəti iş gününün D1 şamına aiddir
  // (serverdəki merge_short_daily kimi: günorta 12:00 UTC-də bazar bağlıdırsa, gün növbətiyə birləşir).
  function dayBucket(t) {
    let d = Math.floor(t / 86400) * 86400;
    for (let i = 0; i < 5 && closedAt(d + 43200); i++) d += 86400;
    return d;
  }
  // Bağlanmış əməliyyatı qrafikdə göstərmək üçün: t anının düşdüyü şamın sırası (şamlar vaxta görə düzülüb).
  // Qrafikdəki ilk şamdan əvvəldirsə -1.
  function barAt(bars, tf, t) {
    const k = tf === "D1" ? dayBucket(t) : t;
    if (!bars.length || k < bars[0].time) return -1;
    let lo = 0, hi = bars.length - 1;
    while (lo < hi) {
      const m = (lo + hi + 1) >> 1;
      if (bars[m].time <= k) lo = m; else hi = m - 1;
    }
    return lo;
  }
  // Taymfreym: giriş-çıxış arası 60 şamdan çox olmayan və girişdən əvvəl ən azı 10 şam olan ən xırdası.
  // Belə yoxdursa, əməliyyatı əhatə edən ən irisi. Çıxışı son şamdan sonra olan taymfreym yalnız çarə qalmayanda.
  // spans: [[tf, { i0, i1, after } | null], ...] xırdadan iriyə.
  function pickTradeTF(spans) {
    for (const strict of [true, false]) {
      let fit = null;
      for (const [tf, sp] of spans) {
        if (!sp || (strict && sp.after)) continue;
        fit = tf;
        const a = sp.i0 ?? sp.i1;
        if (sp.i1 - a <= 60 && a >= 10) return tf;
      }
      if (fit) return fit;
    }
    return null;
  }
  // Dəstək/müqavimət giriş anına görə: yalnız end şamından əvvəl bağlanmış şamlar (sonradan yaranan zirvə/dib yoxdur).
  // Serverdəki structure.find_swings + sr_levels kimi: hər tərəfdə k şam olan fraktal zirvə/diblər,
  // ATR(14)-in yarısı tolerantlıqla qruplaşdırılır; price-dan yuxarı müqavimət, aşağı dəstək, ən yaxın n-i.
  function levelsAt(bars, end, k, price, n = 2) {
    const B = bars.slice(0, Math.max(0, end));
    if (B.length < 2 * k + 15) return null;
    let atr = null;
    for (let i = 0; i < B.length; i++) {
      const tr = i ? Math.max(B[i].high - B[i].low, Math.abs(B[i].high - B[i - 1].close), Math.abs(B[i].low - B[i - 1].close))
        : B[i].high - B[i].low;
      atr = atr === null ? tr : atr + (tr - atr) / 14;
    }
    if (!(atr > 0)) return null;
    const pts = [];
    for (let i = k; i < B.length - k; i++) {
      let hi = true, lo = true;
      for (let j = i - k; j <= i + k && (hi || lo); j++) {
        if (j === i) continue;
        // Bərabər qiymət: soldakı qalib gəlir (serverdəki argmax/argmin kimi).
        if (j < i ? B[j].high >= B[i].high : B[j].high > B[i].high) hi = false;
        if (j < i ? B[j].low <= B[i].low : B[j].low < B[i].low) lo = false;
      }
      if (hi) pts.push(B[i].high);
      if (lo) pts.push(B[i].low);
    }
    const tol = 0.5 * atr;
    const groups = [];
    for (const p of pts.sort((a, b) => a - b)) {
      const g = groups[groups.length - 1];
      if (g && p - g[0] <= tol) g.push(p); else groups.push([p]);
    }
    const lv = groups.map((g) => g.reduce((a, b) => a + b, 0) / g.length);
    return {
      atr,
      support: lv.filter((x) => x < price).sort((a, b) => b - a).slice(0, n),
      resistance: lv.filter((x) => x > price).sort((a, b) => a - b).slice(0, n),
    };
  }
  function tradeDur(sec) {
    const m = Math.max(1, Math.round(sec / 60));
    if (m < 60) return `${m} dəq`;
    const hrs = Math.floor(m / 60), mm = m % 60;
    if (hrs < 48) return mm ? `${hrs} saat ${mm} dəq` : `${hrs} saat`;
    const d = Math.floor(hrs / 24), hh = hrs % 24;
    return hh ? `${d} gün ${hh} saat` : `${d} gün`;
  }
  // Bağlanmış şamlar + analiz anında formalaşan şam + ondan sonrakı canlı 1 dəqiqəlik şamlar (UTC).
  function barsFor(tf) {
    const d = S.candles[tf];
    const bars = d.t.map((t, i) => ({ time: t, open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] }));
    if (d.forming) bars.push({ time: d.forming.t, open: d.forming.o, high: d.forming.h, low: d.forming.l, close: d.forming.c });
    const L = S.liveBars;
    if (L && bars.length) {
      const p = PERIOD_S[tf];
      for (let i = 0; i < L.t.length; i++) {
        const mt = L.t[i];
        if (marketShut("M1", mt)) continue; // bağlı saatın düz qiyməti heç bir şama düşməsin
        const last = bars[bars.length - 1];
        const bt = p ? Math.floor(mt / p) * p : tf === "D1" ? dayBucket(mt) : (mt >= last.time ? last.time : -1);
        if (bt < last.time) continue;
        if (bt === last.time) {
          last.high = Math.max(last.high, L.h[i]);
          last.low = Math.min(last.low, L.l[i]);
          last.close = L.c[i];
        } else {
          bars.push({ time: bt, open: L.o[i], high: L.h[i], low: L.l[i], close: L.c[i] });
        }
      }
    }
    const open = bars.filter((b) => !marketShut(tf, b.time));
    return open.length ? open : bars;
  }
  const shown = (b, intraday) => (intraday ? { ...b, time: tzShift(b.time) } : b);
  function liveChart() {
    if (!S.chart || S.view !== "bot" || !S.candles || !S.candles[S.tf]) return;
    const bars = barsFor(S.tf);
    if (!bars.length) return;
    const intraday = INTRADAY.has(S.tf);
    const from = S.lastShown ?? bars[bars.length - 1].time;
    for (const b of bars) if (b.time >= from) S.series.candles.update(shown(b, intraday));
    if (S.series.rsi) {
      const tail = rsiTail(S.candles[S.tf], bars);
      for (const p of tail) if (p.time >= from) S.series.rsi.update(shown(p, intraday));
      if (tail.length) {
        S.lastVals.rsi = tail[tail.length - 1].value;
        if (!S.hover) legendValues(S.lastVals);
      }
    }
    S.lastShown = bars[bars.length - 1].time;
    if (S.liveLine) S.liveLine.applyOptions({ price: curPrice() });
    legendPrice();
  }
  function renderChart() {
    ensureChart();
    const d = S.candles[S.tf];
    const intraday = INTRADAY.has(S.tf);
    const bars = barsFor(S.tf);
    const w = S.chart.timeScale().width() || $("chart").clientWidth || 800;
    S.chart.applyOptions({ layout: { fontSize: w < 480 ? 11 : 12 }, timeScale: { timeVisible: intraday, secondsVisible: false } });
    S.series.candles.setData(bars.map((b) => shown(b, intraday)));
    S.lastShown = bars.length ? bars[bars.length - 1].time : null;
    // Göstəricilər şamlarla eyni barlardadır (həftə sonu və bayram barları atılır).
    const keep = d.t.map((t) => !marketShut(S.tf, t));
    const T = d.t.map((t) => (intraday ? tzShift(t) : t));
    S.lastVals = {};
    for (const k of IND) {
      const pts = [];
      d.t.forEach((_, i) => { if (keep[i]) pts.push(isNum(d[k][i]) ? { time: T[i], value: d[k][i] } : { time: T[i] }); });
      S.series[k].setData(pts);
      const last = [...pts].reverse().find((x) => isNum(x.value));
      S.lastVals[k] = last && last.time === pts[pts.length - 1].time ? last.value : null;
    }
    S.lastVals.st = S.lastVals.st_up ?? S.lastVals.st_dn;
    S.lastVals.stUp = S.lastVals.st_up !== null;
    syncRsi(true);

    for (const pl of S.lines) S.series.candles.removePriceLine(pl);
    S.liveLine = S.series.candles.createPriceLine({
      price: curPrice(), color: C.gold, lineStyle: LC.LineStyle.Dotted, lineWidth: 1, axisLabelVisible: true, title: "",
    });
    S.lines = [S.liveLine];

    // Səviyyələr: hər tərəfdən ən yaxın iki zona (tam siyahı aşağıdadır). Zonanın eni ATR-in 0.1-i.
    // Tarixçədən bağlanmış əməliyyat göstərilirsə, səviyyələr giriş anına görədir (indikilər deyil), ideya qutusu çəkilmir.
    const viewing = !!viewedTrade();
    const t = tfData(S.tf);
    const levels = [];
    const at = viewing ? tradeLevels() : null;
    if (at) {
      const half = at.atr * 0.1;
      for (const p of at.resistance) levels.push({ price: p, half, color: C.sell, name: "Müqavimət", short: "Müq" });
      for (const p of at.support) levels.push({ price: p, half, color: C.buy, name: "Dəstək", short: "Dəst" });
    } else if (t && t.ok && !viewing) {
      const half = isNum(t.metrics && t.metrics.atr) ? t.metrics.atr * 0.1 : 0;
      for (const lv of (t.levels.resistance || []).slice(0, 2)) levels.push({ price: lv.price, half, color: C.sell, name: "Müqavimət", short: "Müq" });
      for (const lv of (t.levels.support || []).slice(0, 2)) levels.push({ price: lv.price, half, color: C.buy, name: "Dəstək", short: "Dəst" });
    }
    // İdeya qutusu analiz anının barından başlayır.
    const gen = Date.parse(S.latest.generated_utc) / 1000;
    let from = bars.length - 1;
    while (from > 0 && bars[from].time > gen) from--;
    const ideas = (showIdeas() && !viewing ? S.latest.setups : []).filter((s) => s.tf === S.tf && [s.stop_loss, s.entry_low, s.entry_high, s.tp1, s.tp2].every(isNum))
      .map((s) => ({ long: s.direction === "ALIŞ", from, sl: s.stop_loss, el: s.entry_low, eh: s.entry_high, tp1: s.tp1, tp2: s.tp2 }));
    S.overlay.set(levels, ideas);
    applyLayers();

    // Son barlar görünür; sağda ideyanın yazıları üçün boş yer saxlanılır.
    const n = bars.length;
    const vis = Math.round(Math.min(120, Math.max(50, w / 8)));
    const margin = Math.min(150, w * 0.18);
    const right = (margin * vis) / Math.max(1, w - margin);
    S.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - vis), to: n - 1 + right });
    $("chart").setAttribute("aria-label", `${INST.name} ${S.tf} şam qrafiki, son ${n} bar${S.series.rsi ? ", altında RSI 14" : ""}`);

    drawTrade();
    focusTrade();
  }

  // Qrafikin altındakı düymələr həm izahdır, həm də qatları açıb-bağlayır. EMA rəqəmləri kursorun altındakı bara görədir.
  function legendValues(v) {
    const box = $("chart-legend");
    if (!box || !v) return;
    for (const el of box.querySelectorAll("[data-v]")) {
      const k = el.dataset.v;
      if (k === "rsi") {
        el.textContent = isNum(v.rsi) ? v.rsi.toFixed(1) : "";
        // 70-dən yuxarı həddən artıq alınıb, 30-dan aşağı həddən artıq satılıb.
        el.dataset.zone = !isNum(v.rsi) ? "" : v.rsi >= 70 ? "hi" : v.rsi <= 30 ? "lo" : "";
        continue;
      }
      el.textContent = isNum(v[k]) ? px(v[k]) : "";
      if (k === "st") el.dataset.dir = isNum(v.st) ? (v.stUp ? "up" : "down") : "";
    }
  }
  function legendPrice() {
    const el = $("chart-legend") && $("chart-legend").querySelector("[data-price]");
    if (el) el.textContent = `${px(curPrice())} ${livePrice() === null ? "analiz anı" : closedNow() ? "son qiymət" : "canlı"}`;
  }
  function renderLegend() {
    const box = $("chart-legend");
    const focused = box.contains(document.activeElement) ? document.activeElement.dataset.k : null;
    const viewing = !!viewedTrade();
    const hasIdea = !viewing && showIdeas() && S.latest.setups.some((x) => x.tf === S.tf);
    const sw = (kind, color) => h("i", { class: `sw sw--${kind}`, style: color ? `--c:${color}` : null, "aria-hidden": "true" });
    const layer = (k, kind, color, name, val) => h("button", {
      type: "button", class: "layer", "data-k": k, "aria-pressed": String(S.layers[k]), onclick: () => toggleLayer(k),
    }, sw(kind, color), h("span", {}, name), val ? h("span", { class: "layer__val", "data-v": val }) : null);
    fill(box,
      h("span", { class: "layer layer--static" }, sw("dot", C.gold), h("span", {}, "Qiymət"), h("span", { class: "layer__val", "data-price": "" })),
      layer("ema20", "line", C.ema20, "EMA 20", "ema20"),
      layer("ema50", "line", C.ema50, "EMA 50", "ema50"),
      layer("ema200", "thick", alpha(C.ema200, 0.7), "EMA 200", "ema200"),
      layer("st", "step", null, "Supertrend", "st"),
      hasRsi(S.candles && S.candles[S.tf]) ? layer("rsi", "line", C.rsi, "RSI 14", "rsi") : null,
      layer("levels", "zone", null, viewing ? "Səviyyələr (giriş anı)" : "Səviyyələr"),
      hasIdea ? layer("idea", "box", null, `${S.tf} ideyası`) : null,
      viewing ? h("span", { class: "layer layer--static" }, sw("path"), h("span", {}, "Bağlanmış əməliyyat"))
        : S.tradeLines.length ? h("span", { class: "layer layer--static" }, sw("dash", C.parchment),
          h("span", {}, S.draft ? "Yazdığınız əməliyyat" : "Mənim əməliyyatım")) : null);
    legendValues(S.lastVals);
    legendPrice();
    if (focused) { const b = box.querySelector(`[data-k="${focused}"]`); if (b) b.focus(); }
  }

  // ---------- seçilmiş TF detalları ----------
  function renderDetail() {
    const t = tfData(S.tf);
    const box = $("tf-detail");
    if (!t || !t.ok) { fill(box, h("p", { class: "muted" }, `${S.tf}: analiz üçün kifayət qədər bar yoxdur.`)); return; }
    const m = t.metrics;

    const signals = h("div", {},
      h("h3", {}, `${S.tf} siqnalları: ${t.label} ${signed(t.score)}`),
      signalGroups(t),
      h("p", { class: "note" }, `Son bağlanmış bar: ${when(t.bar_time)}`));

    const res = [...(t.levels.resistance || [])].sort((a, b) => b.price - a.price);
    const sup = [...(t.levels.support || [])].sort((a, b) => b.price - a.price);
    const lvl = (lv, cls, name) => h("li", {}, h("span", { class: cls }, name), h("span", {}, px(lv.price), h("span", { class: "muted" }, ` ${lv.touches}×`)));
    const levels = h("div", {},
      h("h3", {}, "Səviyyələr"),
      h("ul", { class: "ladder" },
        res.map((lv) => lvl(lv, "lvl-r", "Müqavimət")),
        h("li", { class: "is-price" }, h("span", {}, "Cari qiymət"), h("span", {}, px(S.latest.price))),
        sup.map((lv) => lvl(lv, "lvl-s", "Dəstək"))),
      h("p", { class: "note" }, "Rəqəmin yanındakı say: zonaya neçə swing toxunub."));

    fill(box, signals, levels, contextPanel(t));
  }

  // Siqnallar qrup-qrup: bal = trend + momentum + struktur töhfələrinin cəmi.
  const SIG_GROUPS = [["trend", "Trend"], ["momentum", "Momentum"], ["structure", "Struktur"]];
  function sigRow(s) {
    return h("li", {},
      h("span", { class: "sig__name" }, s.name), mini(s.value),
      h("span", { class: "sig__note" }, s.note),
      s.detail ? h("span", { class: "sig__detail" }, s.detail) : null);
  }
  function signalGroups(t) {
    const parts = t.parts || {}, weights = t.weights || {};
    if (!Object.keys(parts).length) return h("ul", { class: "signals" }, t.signals.map(sigRow));
    const groups = SIG_GROUPS.filter(([k]) => isNum(parts[k])).map(([k, name]) => {
      const w = weights[k], pts = parts[k];
      return h("section", { class: "sig-group" },
        h("div", { class: "sig-group__head" },
          h("span", { class: "sig-group__name" }, name),
          h("span", { class: "sig-group__pts" },
            h("b", { class: tone(isNum(w) && w ? pts / w : pts) }, signed(pts)),
            isNum(w) ? h("small", {}, ` / ±${Math.round(w * 100)}`) : null)),
        h("ul", { class: "signals" }, t.signals.filter((x) => x.category === k).map(sigRow)));
    });
    const sum = SIG_GROUPS.filter(([k]) => isNum(parts[k]))
      .map(([k, name]) => `${name.toLowerCase()} ${signed(parts[k])}`).join(", ");
    return h("div", {},
      h("p", { class: "sig-sum" }, `Bal üç qrupun töhfələrinin cəmidir: ${sum}. `
        + "Qrup başlığında sağdakı ± qrupun verə biləcəyi ən böyük töhfədir."),
      groups);
  }

  // ---------- kontekst: qiymətin yeri, volatillik, Fibonacci ----------
  function gauge(p, lo, hi, extra) {
    const x = Math.max(0, Math.min(100, p * 100));
    return h("div", { class: "gauge", "aria-hidden": "true" },
      h("div", { class: "gauge__track" }, extra || null, h("span", { class: "gauge__mark", style: `left:${x}%` })),
      h("div", { class: "gauge__ends" }, h("span", {}, lo), h("span", {}, hi)));
  }
  function priceMap(t) {
    const m = t.metrics || {}, st = t.structure || {}, price = S.latest.price;
    const rows = [
      ["Son zirvə", st.last_high], ["Son dib", st.last_low], ["EMA 20", m.ema20], ["EMA 50", m.ema50],
      ["EMA 200", m.ema200], ["Supertrend", m.supertrend],
    ].filter(([, v]) => isNum(v)).sort((a, b) => b[1] - a[1]);
    const above = rows.filter(([, v]) => v > price), below = rows.filter(([, v]) => v <= price);
    const row = ([name, v]) => h("li", {}, h("span", {}, name),
      h("span", {}, px(v), h("span", { class: "ctx-dist" }, ` ${signed(v - price, DIGITS)}`)));
    const emas = [["EMA 20", m.ema20], ["EMA 50", m.ema50], ["EMA 200", m.ema200]].filter(([, v]) => isNum(v));
    const under = emas.filter(([, v]) => price < v).length;
    const summary = !emas.length ? "" : under === emas.length
      ? "Qiymət bütün EMA-lardan aşağıdadır: üstünlük satıcılardadır."
      : under === 0 ? "Qiymət bütün EMA-lardan yuxarıdadır: üstünlük alıcılardadır."
        : `Qiymət ${emas.filter(([, v]) => price >= v).map(([n]) => n).join(" və ")}-dən yuxarı, `
          + `${emas.filter(([, v]) => price < v).map(([n]) => n).join(" və ")}-dən aşağıdadır: trend qarışıqdır.`;
    return h("div", { class: "ctx" },
      h("h4", {}, "Qiymət və əsas xətlər"),
      summary ? h("p", { class: "ctx-lead" }, summary) : null,
      h("ul", { class: "ladder ladder--ctx" },
        above.map(row),
        h("li", { class: "is-price" }, h("span", {}, "Cari qiymət"), h("span", {}, px(price))),
        below.map(row)),
      h("p", { class: "note" }, "Qiymətin üstündəki xətlər müqavimət, altındakılar dəstək rolunu oynaya bilər. "
        + "Sağdakı rəqəm cari qiymətdən məsafədir."));
  }
  function volatility(t) {
    const m = t.metrics || {};
    const rank = m.atr_rank, bw = m.bb_width_pctile;
    const rankTxt = !isNum(rank) ? null
      : rank <= 0.25 ? "sakit: hərəkət son dövrün ən aşağı hissəsindədir"
        : rank >= 0.75 ? "hərəkətli: şamlar son dövrə görə böyükdür" : "normal";
    const bwTxt = !isNum(bw) ? null
      : bw <= 0.2 ? "çox dar: bazar sıxılıb, güclü hərəkət gözlənilə bilər"
        : bw >= 0.8 ? "geniş: güclü hərəkət gedir" : "normal";
    return h("div", { class: "ctx" },
      h("h4", {}, "Volatillik"),
      h("div", { class: "ctx-item" },
        h("div", { class: "ctx-item__head" }, h("span", {}, "ATR, orta şam hərəkəti"),
          h("b", {}, `${px(m.atr)}`, h("small", {}, ` ${isNum(m.atr_pct) ? m.atr_pct.toFixed(2) + "%" : ""}`))),
        isNum(rank) ? [gauge(rank, "sakit", "hərəkətli"),
          h("p", { class: "ctx-text" }, `Son 500 şamın ${pct(rank)}-indən böyükdür: ${rankTxt}.`)] : null,
        h("p", { class: "ctx-text" }, `Bu TF-də bir şam orta hesabla ${px(m.atr)} hərəkət edir. İdeyalarda stop məsafəsi ATR ilə ölçülür.`)),
      isNum(bw) ? h("div", { class: "ctx-item" },
        h("div", { class: "ctx-item__head" }, h("span", {}, "Bollinger eni"), h("b", {}, pct(bw))),
        gauge(bw, "dar", "geniş"),
        h("p", { class: "ctx-text" }, `Son 100 barın ${pct(bw)}-indən genişdir: ${bwTxt}.`)) : null);
  }
  function fibPanel(t) {
    const f = t.fib;
    if (!f || !isNum(f.depth)) return null;
    const up = f.direction === "yüksəliş dalğası";
    const from = up ? f.swing_low : f.swing_high, to = up ? f.swing_high : f.swing_low;
    const move = up ? "geri çəkilib (enib)" : "geri qalxıb";
    const d = f.depth;
    const text = d < 0 ? `Qiymət dalğanın ucunu keçib: yeni ${up ? "zirvə" : "dib"} yaranır, geri çəkilmə yoxdur.`
      : d > 1 ? "Qiymət dalğanın başlanğıcını da keçib: dalğa tam geri alınıb."
        : `Qiymət dalğanın ${pct(d)}-i qədər ${move}. `
          + (d < 0.382 ? "Geri çəkilmə dayazdır: dalğanın istiqaməti güclüdür."
            : d <= 0.618 ? "Qiymət adi geri çəkilmə zonasındadır: trend davam edəndə qiymət çox vaxt burada dönür."
              : d <= 0.786 ? "Geri çəkilmə dərindir: dalğanın istiqaməti zəifləyir."
                : "Geri çəkilmə çox dərindir: dalğa bitmiş ola bilər.");
    const L = f.levels || {};
    const ticks = [["0.382", "38.2"], ["0.500", "50"], ["0.618", "61.8"], ["0.786", "78.6"]];
    const zone = [h("span", { class: "gauge__zone", style: "left:38.2%;width:23.6%" }),
      ticks.map(([k]) => h("span", { class: "gauge__tick", style: `left:${parseFloat(k) * 100}%` }))];
    return h("div", { class: "ctx" },
      h("h4", {}, "Fibonacci, son dalğa"),
      h("p", { class: "ctx-lead" }, `${up ? "Yüksəliş" : "Eniş"} dalğası: ${px(from)} → ${px(to)}`),
      gauge(Math.max(0, Math.min(1, d)), `0% (${up ? "zirvə" : "dib"})`, `100% (${up ? "dib" : "zirvə"})`, zone),
      h("p", { class: "ctx-text" }, text),
      h("dl", { class: "fib-levels" }, ticks.filter(([k]) => isNum(L[k])).map(([k, n]) =>
        h("div", { class: d >= parseFloat(k) - 0.06 && d <= parseFloat(k) + 0.06 ? "is-near" : null },
          h("dt", {}, `${n}%`), h("dd", {}, px(L[k]))))),
      h("p", { class: "note" }, "Kölgəli hissə 38.2–61.8% zonasıdır. 78.6%-dən dərin geri çəkilmə dalğanın bitdiyini göstərə bilər."));
  }
  function contextPanel(t) {
    return h("div", {},
      h("h3", {}, "Kontekst"),
      priceMap(t), volatility(t), fibPanel(t),
      t.warnings.length ? h("ul", { class: "warnings" }, t.warnings.map((w) => h("li", {}, w))) : null);
  }

  // ---------- ideyalar ----------
  function track(s) {
    const pts = [
      { k: "SL", v: s.stop_loss }, { k: "Giriş", v: (s.entry_low + s.entry_high) / 2 },
      { k: "TP1", v: s.tp1 }, { k: "TP2", v: s.tp2 },
    ];
    const lo = Math.min(...pts.map((p) => p.v)), hi = Math.max(...pts.map((p) => p.v));
    const x = (v) => ((v - lo) / (hi - lo || 1)) * 100;
    const entry = pts[1].v;
    const seg = (cls, a, b) => h("span", { class: cls, style: `left:${Math.min(x(a), x(b))}%;width:${Math.abs(x(b) - x(a))}%` });
    return h("div", { class: "track", "aria-hidden": "true" },
      h("span", { class: "track__line" }),
      seg("track__risk", entry, s.stop_loss), seg("track__reward", entry, s.tp2),
      pts.map((p) => h("span", { class: "track__pt", style: `left:${x(p.v)}%` }, h("span", {}, p.k))));
  }
  // Üslubların öz qaydaları (config.yaml: setup.by_horizon), oxunaqlı mətn kimi.
  const TREND_MODE = { score: "balı ideya istiqamətində", not_against: "balı əks istiqamətdə güclü deyil", ema: "qiyməti EMA50-nin ideya tərəfində" };
  function styleRules(rules) {
    const by = (rules && rules.by_horizon) || {};
    const hz = Object.fromEntries((S.latest.horizons || []).map((x) => [x.key, x]));
    return Object.entries(by).map(([k, r]) => {
      const parts = [];
      if (isNum(r.min_score) || isNum(r.min_alignment)) {
        parts.push(`bal ən azı ±${isNum(r.min_score) ? r.min_score : rules.min_score}, uyğunluq ${pct(isNum(r.min_alignment) ? r.min_alignment : rules.min_alignment)}`);
      }
      if (r.trend_tf) parts.push(`${r.trend_tf} ${TREND_MODE[r.trend_mode || "score"] || TREND_MODE.score}`);
      if (isNum(r.min_room_atr)) parts.push(`qarşı səviyyə${r.room_tf ? ` (${r.room_tf} də daxil)` : ""} ən azı ${r.min_room_atr} ATR uzaqdadır`);
      if (r.avoid_extreme) parts.push("giriş TF-in RSI-ı həddən artıq zonada deyil");
      if (isNum(r.min_atr_rank)) parts.push(`bazar sakit deyil (giriş TF-in ATR-i son 500 şamın ən aşağı ${pct(r.min_atr_rank)}-ində deyil)`);
      if (isNum(r.tp1_r) || isNum(r.tp2_r)) {
        parts.push(`TP1 ${isNum(r.tp1_r) ? r.tp1_r : rules.tp1_r}R, TP2 ${isNum(r.tp2_r) ? r.tp2_r : rules.tp2_r}R`);
      }
      if (r.cooldown_bars) {
        const n = `${r.cooldown_bars} ${hz[k] ? hz[k].setup_tf : ""} şamı`.replace("  ", " ");
        parts.push(rules.cooldown_mode === "warn"
          ? `stopdan sonra ${n} ərzində ideya xəbərdarlıqla göstərilir` : `stopdan sonra ${n} fasilə`);
      }
      return parts.length ? `${hz[k] ? hz[k].name : k}: ${parts.join("; ")}.` : null;
    }).filter(Boolean);
  }
  // min_room_atr: qarşı səviyyə (satışda dəstək, alışda müqavimət) bundan (ATR ilə) yaxındırsa ideya verilmir.
  function minRoomOf(key) {
    const r = S.latest.setup_rules || {}, own = (r.by_horizon || {})[key];
    return own && isNum(own.min_room_atr) ? own.min_room_atr : r.min_room_atr || 0;
  }
  const atrOf = (tf) => {
    const t = (S.latest.timeframes || []).find((x) => x.tf === tf && x.ok);
    return t && t.metrics && isNum(t.metrics.atr) ? t.metrics.atr : null;
  };
  // min_atr_rank: giriş TF-in ATR-i son 500 şamın ən aşağı payındadırsa həmin üslubda ideya verilmir.
  function atrRankOf(tf) {
    const t = (S.latest.timeframes || []).find((x) => x.tf === tf && x.ok);
    return t && t.metrics && isNum(t.metrics.atr_rank) ? t.metrics.atr_rank : null;
  }
  function quietStyles() {
    const by = ((S.latest.setup_rules || {}).by_horizon) || {};
    return (S.latest.horizons || []).filter((x) => by[x.key] && isNum(by[x.key].min_atr_rank)).map((x) => {
      const rank = atrRankOf(x.setup_tf);
      return { name: x.name, tf: x.setup_tf, lim: by[x.key].min_atr_rank, rank };
    }).filter((q) => q.rank !== null && q.rank <= q.lim);
  }
  function ideasFooter() {
    const L = S.latest;
    const paused = (L.paused || []).map((x) => h("p", {}, x.blocks === false
      ? `${x.horizon_name} ${x.direction === "ALIŞ" ? "alış" : "satış"}: bu istiqamətdə son ideya stopla bağlanıb. ${when(x.until)}-dək bu istiqamətdə ideyalar xəbərdarlıqla göstərilir.`
      : `${x.horizon_name} ${x.direction === "ALIŞ" ? "alış" : "satış"} ideyası fasilədədir: bu istiqamətdə son ideya stopla bağlanıb. Fasilə ${when(x.until)} bitir.`));
    const quiet = quietStyles().map((q) => h("p", {},
      `${q.name}: bazar sakitdir (${q.tf} ATR-i son 500 şamın ən aşağı ${pct(q.lim)}-indədir), yeni ideya verilmir.`));
    const rules = styleRules(L.setup_rules);
    const room = (L.setup_rules || {}).min_room_atr;
    const wide = Object.values((L.setup_rules || {}).by_horizon || {}).some((r) => isNum(r.min_room_atr));
    if (room) rules.push(`${wide ? "Öz həddi yazılmayan üslublar" : "Bütün üslublar"}: qarşı səviyyə (satışda dəstək, alışda müqavimət) ən azı ${room} ATR uzaqdadır; bu, ehtiyat qaydasıdır, keçmiş datada orta nəticəni dəyişmir.`);
    if (!paused.length && !quiet.length && !rules.length) return null;
    return h("div", { class: "ideas__foot" }, paused, quiet,
      rules.length ? h("p", { class: "note" }, "Üslubların əlavə qaydaları (keçmiş data yoxlaması ilə seçilib): ", rules.join(" ")) : null);
  }
  // Qrafik bölməsində ideyaların qısa siyahısı: səviyyələr kartlara keçmədən görünür.
  // Alət online deyilsə ideyalar göstərilmir: səbəbi və onu online etmək yolu.
  function hiddenIdeasText() {
    const name = INST.symbol || INST.name;
    return MODE() === "watch"
      ? `İdeyalar yalnız online alət üçün göstərilir. ${name} izləmədədir: açıq əməliyyatlarınız Qrafik bölməsində izlənir. Online alət: ${pairName(S.online)}.`
      : `İdeyalar yalnız online alət üçün göstərilir. ${name} offline-dır, online alət: ${pairName(S.online)}.`;
  }
  // ---------- gözləmə: istiqamət var, amma qiymət qarşı səviyyənin yanındadır ----------
  // Bu ideya deyil: giriş, stop və hədəf yoxdur. Kart yalnız nəyi gözləmək lazım olduğunu deyir.
  const waits = () => (showIdeas() ? S.latest.waiting || [] : []);
  function waitWords(w) {
    const long = w.direction === "ALIŞ";
    return long
      ? { long, dir: "Alış", wall: "müqavimət", at: "müqavimətinin", own: "dəstək", side: "müqavimətin altında", turn: "aşağı qayıda bilər", back: "ensin", past: "yuxarı" }
      : { long, dir: "Satış", wall: "dəstək", at: "dəstəyinin", own: "müqavimət", side: "dəstəyin üstündə", turn: "yuxarı qayıda bilər", back: "qalxsın", past: "aşağı" };
  }
  function waitSteps(w, p) {
    const t = waitWords(w);
    const through = t.long ? p - w.break_level : w.break_level - p;
    let pull;
    if (isNum(w.free_from) && isNum(w.zone)) {
      const left = t.long ? p - w.free_from : w.free_from - p, passed = t.long ? p < w.zone : p > w.zone;
      const met = left <= 0 && !passed;
      pull = { met, text: `Geri çəkilmə: qiymət ${px(Math.min(w.free_from, w.zone))}–${px(Math.max(w.free_from, w.zone))} zonasına ${t.back} (${px(w.zone)}: ${t.own}).`,
        live: met ? "Qiymət zonadadır: yeni analiz edin." : passed ? "Qiymət zonanı keçib: yeni analiz edin." : `${dist(left)} qalır.` };
    } else {
      pull = { met: false, text: `Geri çəkilmə: yaxın səviyyələrin arası ${dist(w.min_gap)}-dan azdır, ona görə qiymət geri çəkilsə də ${t.dir.toLowerCase()} üçün yer açılmır.`, live: "Qırılmanı gözləyin." };
    }
    const far = Math.abs(w.break_level - w.level) > 0.005 ? ` (${px(w.level)} səviyyəsindən sonra da yaxın ${t.wall} var)` : "";
    return [
      pull,
      { met: false, text: `Qırılma: ${w.tf} şamı ${px(w.break_level)} səviyyəsindən ${t.past} bağlansın${far}.`,
        live: through > 0 ? `Qiymət səviyyəni keçib: ${w.tf} şamının bağlanmasını gözləyin, sonra yeni analiz edin.` : `${dist(-through)} qalır.` },
    ];
  }
  function waitCard(w) {
    const t = waitWords(w);
    const why = w.gap > 0
      ? `Qiymət ${w.level_tf} ${px(w.level)} ${t.at} yanındadır: arada ${dist(w.gap)} var, ideya üçün ən azı ${dist(w.min_gap)} lazımdır. ` +
        `Buradan qiymət ${t.turn}, ona görə ${t.side} ${t.dir.toLowerCase()} ideyası verilmir.`
      : `Qiymət ${w.level_tf} ${px(w.level)} səviyyəsini ${t.past} keçib, amma son bağlanmış ${w.tf} şamı hələ onun əvvəlki tərəfindədir. ` +
        `Bağlanışla təsdiqlənməyən qırılmadan sonra qiymət ${t.turn}, ona görə ${t.dir.toLowerCase()} ideyası hələ verilmir.`;
    return h("article", { class: "idea is-wait" },
      h("div", {},
        h("p", { class: "idea__dir" }, "Gözləyin"),
        h("p", { class: "idea__meta" }, `${w.horizon_name}, istiqamət ${t.dir.toLowerCase()}, giriş taymfreymi ${w.tf}`),
        h("button", { type: "button", class: "idea__show", onclick: () => setTF(w.tf, { scroll: true }) }, `${w.tf} qrafikində göstər`)),
      h("div", {},
        h("p", { class: "wait__why" }, why),
        h("p", { class: "help__title" }, "Nəyi gözləmək lazımdır:"),
        h("ul", { class: "wait__steps", "data-key": `${w.horizon_key}:${w.direction}` }),
        h("p", { class: "idea__keep" }, "Sonra yeni analiz edin: istiqamət və digər şərtlər dəyişməyibsə, ideya giriş, stop və hədəflərlə veriləcək. Səviyyələr yeni şamlarla yenilənir.")));
  }
  function renderWaitsLive(p) {
    for (const el of document.querySelectorAll(".wait__steps")) {
      const w = waits().find((x) => `${x.horizon_key}:${x.direction}` === el.dataset.key);
      if (w) fill(el, waitSteps(w, p).map((x) => h("li", { class: x.met ? "is-met" : null }, x.text, " ", h("strong", {}, x.live))));
    }
  }
  function waitRow(w) {
    const t = waitWords(w);
    return h("button", {
      type: "button", class: "chartidea is-wait", "aria-pressed": String(w.tf === S.tf),
      "aria-label": `Gözləmə: ${t.dir}, ${w.horizon_name}, ${w.tf}: ${w.tf} qrafikini göstər`, onclick: () => setTF(w.tf),
    },
    h("span", { class: "chartidea__dir" }, "Gözlə"),
    h("span", { class: "chartidea__who" }, `${w.horizon_name}, ${w.tf}, ${t.dir.toLowerCase()}`),
    h("span", { class: "chartidea__lv", "aria-hidden": "true" },
      h("span", {}, `${px(w.level)} ${t.at} yanındadır. İdeya üçün: ${isNum(w.free_from) ? `${px(Math.min(w.free_from, w.zone))}–${px(Math.max(w.free_from, w.zone))} zonası və ya ` : ""}${w.tf} bağlanışı ${px(w.break_level)} səviyyəsindən ${t.past}.`)));
  }

  function renderChartIdeas() {
    const L = S.latest;
    const box = $("chart-ideas");
    const toIdeas = (text) => h("button", { type: "button", class: "linkbtn", onclick: () => setPanel("ideyalar") }, text);
    if (!showIdeas()) {
      fill(box, h("p", { class: "chartideas__foot" }, h("span", {}, hiddenIdeasText())));
      return;
    }
    const rest = waits().map(waitRow);
    if (!L.setups.length) {
      fill(box, rest, h("p", { class: "chartideas__foot" }, h("span", {}, "Hazırda şərtləri ödəyən ideya yoxdur."), toIdeas("Səbəbi İdeyalar bölməsində")));
      return;
    }
    fill(box, L.setups.map((s) => {
      const long = s.direction === "ALIŞ";
      const lv = (label, value) => h("span", {}, h("b", {}, label + " "), value);
      return h("button", {
        type: "button", class: "chartidea " + (long ? "is-long" : "is-short"), "aria-pressed": String(s.tf === S.tf),
        "aria-label": `${long ? "Alış" : "Satış"}, ${s.horizon_name}, ${s.tf}: ${s.tf} qrafikini göstər`, onclick: () => setTF(s.tf),
      },
      h("span", { class: "chartidea__dir " + (long ? "is-buy" : "is-sell") }, long ? "Alış" : "Satış"),
      h("span", { class: "chartidea__who" }, `${s.horizon_name}, ${s.tf}`,
        s.paused_until ? h("span", { class: "chartidea__pause" }, "stopdan sonra") : null),
      h("span", { class: "chartidea__lv", "aria-hidden": "true" },
        lv("Giriş", `${px(s.entry_low)}–${px(s.entry_high)}`), lv("SL", px(s.stop_loss)), lv("TP1", px(s.tp1)), lv("TP2", px(s.tp2))));
    }), rest, h("p", { class: "chartideas__foot" },
      h("span", {}, "Sətrə basın: ideyanın taymfreymi açılır, SL və TP xətləri qrafikdə görünür."),
      toIdeas("Yoxlama siyahısı İdeyalar bölməsində")));
  }
  function renderIdeas() {
    const L = S.latest;
    const n = showIdeas() ? L.setups.length : 0;
    $("ideas-count").textContent = n || "";
    $("t-ideyalar").setAttribute("aria-label", n ? `İdeyalar, ${n} ideya` : "İdeyalar");
    renderChartIdeas();
    if (!showIdeas()) {
      const name = INST.symbol || INST.name;
      fill($("ideas"), h("div", { class: "empty" },
        h("p", {}, hiddenIdeasText()),
        h("p", {}, h("button", { type: "button", class: "modebar__btn", "aria-label": `${name} online et`,
          onclick: () => setOnline(PAIR, $("p-ideyalar")) }, "Online et"))));
      return;
    }
    const wait = waits().map(waitCard);
    if (!L.setups.length && wait.length) {
      fill($("ideas"), wait, ideasFooter());
      renderIdeasLive();
      return;
    }
    if (!L.setups.length) {
      const best = [...L.horizons].sort((a, b) => Math.abs(b.score) - Math.abs(a.score))[0];
      const r = L.setup_rules;
      fill($("ideas"), h("div", { class: "empty" },
        h("p", {}, "Hazırda şərtləri ödəyən ideya yoxdur."),
        h("p", {}, `İdeya üçün üslub qrupunun balı ən azı ±${r.min_score}, uyğunluğu ${pct(r.min_alignment)} olmalıdır. ` +
          (best ? `Ən yaxın: ${best.name}, bal ${signed(best.score)}, uyğunluq ${pct(best.alignment)}.` : ""))),
        ideasFooter());
      return;
    }
    const focused = document.activeElement && document.activeElement.classList.contains("lotpick__in") ? document.activeElement.id : null;
    fill($("ideas"), L.setups.map((s) => {
      const long = s.direction === "ALIŞ";
      const rr = (Math.abs(s.tp2 - (s.entry_low + s.entry_high) / 2) / s.risk).toFixed(1);
      return h("article", { class: "idea " + (long ? "is-long" : "is-short") },
        h("div", {},
          h("p", { class: "idea__dir " + (long ? "is-buy" : "is-sell") }, long ? "Alış" : "Satış"),
          h("p", { class: "idea__meta" }, `${s.horizon_name}, giriş taymfreymi ${s.tf}`),
          h("p", { class: "idea__conf" }, `Etibar: ${s.confidence.toLowerCase()} (${pct(s.confidence_value)})`),
          h("button", { type: "button", class: "idea__show", onclick: () => setTF(s.tf, { scroll: true }) }, `${s.tf} qrafikində göstər`)),
        h("div", {},
          h("dl", { class: "idea__nums" },
            h("div", {}, h("dt", {}, "Giriş zonası"), h("dd", {}, `${px(s.entry_low)}–${px(s.entry_high)}`)),
            h("div", {}, h("dt", {}, "Stop"), h("dd", { class: "is-sell" }, px(s.stop_loss))),
            h("div", {}, h("dt", {}, "TP1"), h("dd", { class: "is-buy" }, px(s.tp1))),
            h("div", {}, h("dt", {}, "TP2"), h("dd", { class: "is-buy" }, px(s.tp2))),
            h("div", {}, h("dt", {}, PIP ? "Risk, pip" : `Risk, $/${INST.unit}`),
              h("dd", {}, PIP ? (s.risk / PIP).toFixed(1) : px(s.risk), h("span", { class: "muted" }, ` 1:${rr}`)))),
          ideaLot(s),
          track(s),
          s.paused_until ? pauseNote(s) : null,
          h("p", { class: "idea__live", "data-key": `${s.horizon_key}:${s.direction}` }),
          s.notes.length ? h("ul", { class: "idea__notes" }, s.notes.map((n) => h("li", {}, n))) : null,
          h("div", { class: "idea__help", "data-key": `${s.horizon_key}:${s.direction}` })));
    }), wait, ideasFooter());
    if (focused && $(focused)) $(focused).focus({ preventScroll: true });
    renderIdeasLive();
  }
  // Stopdan sonrakı fasilə (cooldown_mode: warn): ideya göstərilir, amma xəbərdarlıqla.
  // Keçmiş data yoxlaması fasilədə verilən ideyaların nəticəsini ayrıca hesablayır.
  const simOf = (key) => (S.backtest && S.backtest.simulation ? S.backtest.simulation.find((m) => m.key === key) : null) || null;
  function pauseHistory(m) {
    const w = m && m.warned, c = m && m.clean;
    if (!w || !w.closed) return "";
    return ` Keçmiş data yoxlamasında belə ideyalar: ${w.closed} ideya, orta ${r2(w.avg_r)}` +
      (c && c.closed ? `; qalan ideyalar: orta ${r2(c.avg_r)}.` : ".");
  }
  function pauseNote(s) {
    const dir = s.direction === "ALIŞ" ? "alış" : "satış";
    return h("p", { class: "idea__pause" }, h("strong", {}, "Xəbərdarlıq: stopdan sonrakı fasilə."),
      ` Bu istiqamətdə son ${s.horizon_name} ${dir} ideyası stopla bağlanıb, fasilə ${when(s.paused_until)} bitir. ` +
      "İdeya göstərilir, amma belə vaxtda girişə ehtiyatla yanaşın." + pauseHistory(simOf(s.horizon_key)));
  }
  // İdeya kartında: qiymətin stop və TP1-ə məsafəsi.
  function renderIdeasLive() {
    if (!S.latest) return;
    const p = curPrice();
    for (const el of document.querySelectorAll(".idea__live")) {
      const s = S.latest.setups.find((x) => `${x.horizon_key}:${x.direction}` === el.dataset.key);
      if (!s) continue;
      const long = s.direction === "ALIŞ";
      const toSL = long ? p - s.stop_loss : s.stop_loss - p;
      const toTP = long ? s.tp1 - p : p - s.tp1;
      const parts = [`${priceLabel()} ${px(p)}: `];
      if (toSL <= 0) parts.push("stop səviyyəsi keçilib.");
      else if (toTP <= 0) parts.push("TP1 səviyyəsi keçilib.");
      else parts.push(`stopa ${dist(toSL)}, TP1-ə ${dist(toTP)} qalır.`);
      el.textContent = parts.join("");
    }
    for (const el of document.querySelectorAll(".idea__help")) {
      const s = S.latest.setups.find((x) => `${x.horizon_key}:${x.direction}` === el.dataset.key);
      if (s) fill(el, ideaHelp(s, p));
    }
    renderWaitsLive(p);
  }

  // ---------- əməliyyat köməkçisi: giriş vəziyyəti, yoxlama siyahısı ----------
  const NEWS_AHEAD_H = 4;
  const NEWS_AFTER_MIN = 30;
  function entryState(s, p) {
    const long = s.direction === "ALIŞ";
    const toSL = long ? p - s.stop_loss : s.stop_loss - p;
    const toTP1 = long ? s.tp1 - p : p - s.tp1;
    if (toSL <= 0) return { key: "stop", cls: "is-bad", head: "Stop səviyyəsi keçilib.", text: "İdeya köhnəlib. Analizi yeniləyin və yeni ideyaya baxın." };
    if (toTP1 <= 0) return { key: "tp1", cls: "is-bad", head: "TP1 artıq keçilib.", text: "Hərəkət olub, bu ideya ilə giriş gecdir. Növbəti analizi gözləyin." };
    if (p >= s.entry_low && p <= s.entry_high) return { key: "in", cls: "is-ok", head: "Qiymət giriş zonasındadır.", text: "", entry: p };
    const ahead = long ? p > s.entry_high : p < s.entry_low; // ideya istiqamətində uzaqlaşıb
    const edge = long ? (ahead ? s.entry_high : s.entry_low) : (ahead ? s.entry_low : s.entry_high);
    const gap = Math.abs(p - edge);
    if (ahead) {
      const risk = Math.abs(p - s.stop_loss);
      const rr = Math.abs(s.tp2 - p) / risk;
      return {
        key: "away", cls: "is-warn", entry: edge,
        head: `Qiymət zonadan ${dist(gap)} ${long ? "yuxarı" : "aşağı"} gedib.`,
        text: `İndi girsəniz, eyni stopla risk ${dist(risk)}, TP2-yə qədər 1:${rr.toFixed(1)} olur. ` +
          `Qiymətin arxasınca qaçmayın: zonaya ${long ? "Buy" : "Sell"} Limit ${px(edge)} qoymaq və ya bir az sonra analizi yeniləmək olar.`,
      };
    }
    // Qiymət zonadan stopa tərəf çıxıb: limit order mənasızdır, hesab cari qiymətlədir.
    return {
      key: "against", cls: "is-warn", entry: p,
      head: `Qiymət zonadan stopa tərəf ${dist(gap)} çıxıb.`,
      text: `Stopa ${dist(toSL)} qalır. Bu, ideyanın zəiflədiyini göstərə bilər; analizi yeniləyib baxmaq daha ehtiyatlıdır.`,
    };
  }
  // Yaxın 4 saatda və ya son 30 dəqiqədə alətin ölkələri üzrə yüksək təsirli xəbər; təqvim alınmayıbsa undefined.
  function newsNear() {
    const f = S.latest.fundamental;
    if ((f.errors || []).some((e) => e.includes("təqvim"))) return undefined;
    const now = Date.now();
    return [...(f.recent || []), ...(f.upcoming || [])]
      .map((e) => ({ ...e, ms: new Date(e.time).getTime() }))
      .filter((e) => e.ms >= now - NEWS_AFTER_MIN * 60000 && e.ms <= now + NEWS_AHEAD_H * 3600000)
      .sort((a, b) => a.ms - b.ms)[0] || null;
  }
  function checklist(s, st, p) {
    const items = [];
    items.push({ ok: st.key === "in", text: st.key === "in" ? "Qiymət giriş zonasındadır" : "Qiymət giriş zonasında deyil" });
    items.push(typeof s.tf_confirms === "boolean"
      ? { ok: s.tf_confirms, text: `Giriş taymfreymi (${s.tf}) ${s.tf_confirms ? "təsdiqləyir" : "hələ təsdiqləmir"}` }
      : { ok: null, text: "Giriş taymfreyminin təsdiqi bilinmir" });
    const need = minRoomOf(s.horizon_key) * (atrOf(s.tf) || 0);
    if (need > 0) {
      // Analizdən sonra qiymət qarşı səviyyəyə yaxınlaşa bilər: şərt canlı qiymətlə yenidən yoxlanılır.
      const long = s.direction === "ALIŞ", wall = long ? "Müqavimət" : "Dəstək";
      const gap = isNum(s.opposite) ? (long ? s.opposite - p : p - s.opposite) : null;
      items.push(gap === null ? { ok: true, text: `${long ? "Yuxarıda" : "Aşağıda"} yaxın ${wall.toLowerCase()} yoxdur` }
        : gap >= need ? { ok: true, text: `${wall} ${px(s.opposite)} kifayət qədər uzaqdır: ${dist(gap)} (ən azı ${dist(need)})` }
          : gap >= 0 ? { ok: false, text: `Qiymət ${wall.toLowerCase()} ${px(s.opposite)} səviyyəsinə yaxınlaşıb (${dist(gap)}): buradan ${long ? "alış" : "satış"} risklidir` }
            : { ok: null, text: `${wall} ${px(s.opposite)} keçilib: ${s.tf} şamının bağlanmasını gözləyin` });
    }
    if (!isNum(S.latest.fundamental.score)) {
      items.push({ ok: null, text: S.latest.fundamental.note ? "Fundamental bal bu alət üçün hesablanmır" : "Fundamental data yoxdur" });
    }
    else if (s.fund_agrees === false) items.push({ ok: false, text: "Fundamental fon əks istiqamətdədir" });
    else items.push({ ok: true, text: s.fund_agrees ? "Fundamental fon ideyanı dəstəkləyir" : "Fundamental fon neytraldır, əks deyil" });
    const ev = newsNear();
    if (ev === undefined) items.push({ ok: null, text: "Xəbər təqvimi alınmayıb" });
    else if (ev) items.push({ ok: false, text: `Yüksək təsirli xəbər: ${evTitle(ev)}, ${ev.ms > Date.now() ? inHours(ev.time) : "indicə çıxıb"}` });
    else items.push({ ok: true, text: `Yaxın ${NEWS_AHEAD_H} saatda ${regions()} üzrə yüksək təsirli xəbər yoxdur` });
    const own = ((S.latest.setup_rules || {}).by_horizon || {})[s.horizon_key];
    if (own && own.cooldown_bars) {
      items.push(s.paused_until
        ? { ok: false, text: `Stopdan sonrakı fasilədədir: bu istiqamətdə son ideya stopla bağlanıb (${when(s.paused_until)} bitir)` }
        : { ok: true, text: "Stopdan sonrakı fasilədə deyil" });
    }
    if (own && isNum(own.min_atr_rank)) {
      const rank = atrRankOf(s.tf);
      items.push(rank === null
        ? { ok: null, text: "Bazarın hərəkətliliyi (ATR) bilinmir" }
        : rank > own.min_atr_rank
          ? { ok: true, text: `Bazar sakit deyil: ${s.tf} ATR-i son 500 şamın ${pct(rank)}-indən yüksəkdir` }
          : { ok: false, text: `Bazar sakitdir: ${s.tf} ATR-i son 500 şamın ən aşağı ${pct(own.min_atr_rank)}-indədir` });
    }
    const sim = simOf(s.horizon_key);
    if (!sim || !sim.stats.closed) items.push({ ok: null, text: "Bu üslub keçmiş data ilə yoxlanmayıb" });
    else {
      const good = sim.stats.avg_r > 0;
      items.push({ ok: good, text: `Üslubun keçmiş nəticəsi ${good ? "müsbətdir" : "müsbət deyil"}: orta ${r2(sim.stats.avg_r)}, ${sim.stats.closed} ideya` });
    }
    return items;
  }
  const MARK = { true: ["✓", "is-ok", "ödənir"], false: ["✗", "is-no", "ödənmir"], null: ["–", "is-na", "bilinmir"] };
  function ideaHelp(s, p) {
    const st = entryState(s, p);
    const keep = h("p", { class: "idea__keep" }, "Kart hər yeni analizlə dəyişir. Əməliyyat açsanız, Qrafik bölməsində ",
      h("button", { type: "button", class: "linkbtn", onclick: () => openTradeForm(s) }, "\"Əməliyyat əlavə et\""), " düyməsi ilə səviyyələrini yazın.");
    const head = h("p", { class: "idea__entry " + st.cls }, h("strong", {}, st.head), st.text ? " " + st.text : null);
    if (st.key === "stop" || st.key === "tp1") return [head, keep];
    const items = checklist(s, st, p);
    const known = items.filter((i) => i.ok !== null);
    const pass = known.filter((i) => i.ok).length;
    return [
      head,
      h("div", {},
        h("p", { class: "help__title" }, `Yoxlama: ${pass} / ${known.length} şərt ödənir`),
        h("ul", { class: "checklist" }, items.map((i) => {
          const [glyph, cls, label] = MARK[i.ok];
          return h("li", {}, h("span", { class: "mark " + cls, "aria-hidden": "true" }, glyph),
            h("span", {}, h("span", { class: "sr-only" }, label + ": "), i.text));
        }))),
      keep,
    ];
  }
  // ---------- mənim əməliyyatlarım: istifadəçinin öz əməliyyatları ----------
  // Brauzerin yaddaşında (localStorage) saxlanır; analiz kodu yazılıbsa, saytın serveri (api/sync) vasitəsilə
  // bütün cihazlarda eyniləşdirilir (aşağıda "cihazlar arası eyniləşdirmə").
  // Siyahı bütün alətlərindir, hər əməliyyat öz alətini (pair) daşıyır: səhifədə yalnız seçilmiş alətinkilər görünür.
  const TRADES_KEY = "goldbt.trades";
  const OLD_TRADE_KEY = "goldbt.trade"; // köhnə forma: bir əməliyyat
  const HIST_MAX = 300; // hər alət üçün tarixçədə saxlanan bağlanmış əməliyyatların sayı
  const HIST_SHOW = 10;
  const TRADE_FIELDS = { entry: "mt-entry", sl: "mt-sl", tp: "mt-tp" };
  const TRADE_NAME = { entry: "Giriş", sl: "Stop Loss", tp: "Take Profit" };
  const FIELD_ID = { ...TRADE_FIELDS, lot: "mt-lot" }; // xəta olan xananın id-si (lot qiymət deyil, qrafikdə xətti yoxdur)
  const TRADE_BAND = 0.2; // cari qiymətdən ±20%-dən uzaq rəqəm yəqin ki, yazı səhvidir
  // Hesabın leverec-i (MT5 demo hesabı: 1:300). Zərər və mənfəəti dəyişmir, yalnız marjanı:
  // marja = giriş qiyməti × lotdakı vahid (0.01 lot: qızılda 1 unsiya) / leverec, dollarla.
  const LEVERAGE = 300;
  const posNum = (x) => isNum(x) && x > 0;
  const plausible = (v) => posNum(v) && (!S.latest || Math.abs(v - curPrice()) <= curPrice() * TRADE_BAND);
  const newId = () => Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  const nowIso = () => new Date().toISOString();
  const isoOr = (x) => (typeof x === "string" && /^\d{4}-\d\d-\d\dT[\d:.]+Z$/.test(x) ? x : null);
  const resCls = (x) => (x > CENT ? "is-buy" : x < -CENT ? "is-sell" : null);
  const moneyCls = (x) => (x >= 0.005 ? "is-buy" : x <= -0.005 ? "is-sell" : null); // dollar məbləği: sentin yarısı
  // İstiqamət TP-dən bilinir: stop sonradan girişə və ya mənfəətə çəkilə bilər, TP isə həmişə mənfəət tərəfindədir.
  const isLong = (T) => T.tp > T.entry;
  // Zərər tərəfindəki stop məsafəsi (R-in vahidi); stop girişdə və ya mənfəətdədirsə null.
  function lossRisk(T) {
    const r = (isLong(T) ? 1 : -1) * (T.entry - T.sl);
    return r > CENT ? r : null;
  }
  function cleanTrade(t) {
    if (!t || typeof t !== "object" || !posNum(t.entry) || !posNum(t.sl) || !posNum(t.tp) || t.tp === t.entry) return null;
    const out = {
      id: typeof t.id === "string" && t.id ? t.id : newId(),
      // Alət dəyişmir. Naməlum (amma düzgün yazılmış) alətin əməliyyatı saxlanır, sadəcə burada göstərilmir.
      pair: typeof t.pair === "string" && PAIR_RE.test(t.pair) ? t.pair : LEGACY_PAIR,
      entry: t.entry, sl: t.sl, tp: t.tp,
      lot: isNum(t.lot) && lotOk(roundLot(t.lot)) ? roundLot(t.lot) : LOT_MIN,
      style: typeof t.style === "string" ? t.style : null,
      risk0: posNum(t.risk0) ? t.risk0 : lossRisk(t),
      added: typeof t.added === "string" ? t.added : null,
      upd: isoOr(t.upd), // son dəyişiklik: cihazlar arasında hansı variantın daha yeni olduğu
    };
    if (typeof t.closed === "string" && posNum(t.exit)) { out.closed = t.closed; out.exit = t.exit; }
    return out;
  }
  // Silinmiş əməliyyatların izi: başqa cihaz köhnə nüsxəsini göndərəndə silinən əməliyyat geri qayıtmasın.
  const cleanGone = (list) => (Array.isArray(list) ? list : [])
    .filter((g) => g && typeof g.id === "string" && isoOr(g.upd)).map((g) => ({ id: g.id, upd: g.upd }));
  function loadTrades() {
    try {
      const raw = JSON.parse(localStorage.getItem(TRADES_KEY) || "null");
      S.trades = raw && Array.isArray(raw.trades) ? raw.trades.map(cleanTrade).filter(Boolean) : [];
      S.gone = cleanGone(raw && raw.gone);
    } catch { S.trades = []; S.gone = []; }
    const drop = S.trades.filter((t) => REMOVED_PAIRS.includes(t.pair));
    if (drop.length) {
      const at = nowIso();
      S.trades = S.trades.filter((t) => !REMOVED_PAIRS.includes(t.pair));
      S.gone.push(...drop.map((t) => ({ id: t.id, upd: at })));
      storeTrades();
    }
  }
  function storeTrades() {
    try { localStorage.setItem(TRADES_KEY, JSON.stringify({ v: 2, trades: S.trades, gone: S.gone })); return true; } catch { return false; }
  }
  // İstifadəçinin dəyişikliyi: yaddaşa yazılır və digər cihazlara göndərilir.
  function saveTrades() {
    const closed = S.trades.filter((t) => t.closed && t.pair === PAIR).sort((a, b) => a.closed.localeCompare(b.closed));
    const drop = new Set(closed.slice(0, Math.max(0, closed.length - HIST_MAX)).map((t) => t.id));
    if (drop.size) S.trades = S.trades.filter((t) => !drop.has(t.id));
    const ok = storeTrades();
    localChanged();
    applyMode(); // açıq əməliyyat əlavə olunub və ya bağlanıb: alət izləməyə keçə və ya çıxa bilər
    return ok;
  }
  // Köhnə formada yazılmış əməliyyat siyahıya köçür; yarımçıqdırsa, "Əlavə et" formasına doldurulur.
  function migrateOldTrade() {
    try {
      const old = JSON.parse(localStorage.getItem(OLD_TRADE_KEY) || "null");
      if (old && typeof old === "object") {
        const t = cleanTrade({ pair: LEGACY_PAIR, entry: old.entry, sl: old.sl, tp: old.tp, style: old.style, added: new Date().toISOString() });
        if (t) S.trades.push(t);
        else if (PAIR === LEGACY_PAIR && [old.entry, old.sl, old.tp].some(posNum)) S.draftSeed = old;
        if (!t || saveTrades()) localStorage.removeItem(OLD_TRADE_KEY);
      }
      localStorage.removeItem("goldbt.risk"); // köhnə lot hesabının parametrləri
    } catch { /* yaddaş bağlıdır və ya pozulub */ }
  }
  // Yalnız seçilmiş alətin əməliyyatları: başqa alətin əməliyyatı bu alətin qiyməti ilə hesablanmır.
  const myTrades = () => S.trades.filter((t) => t.pair === PAIR);
  const openTrades = () => myTrades().filter((t) => !t.closed);
  const findTrade = (id) => myTrades().find((t) => t.id === id) || null;
  function newestOpenId() { const o = openTrades(); return o.length ? o[o.length - 1].id : null; }
  // Qrafikdəki xətlər: forma açıqdırsa yazılan rəqəmlər, yoxsa seçilmiş açıq əməliyyat.
  // Tarixçədən bağlanmış əməliyyat göstərilirsə, açıq əməliyyatın xətləri gizlənir.
  function shownTrade() {
    if (viewedTrade()) return null;
    if (S.draft) return S.draft;
    const t = findTrade(S.selTrade);
    return t && !t.closed ? t : null;
  }
  // Qrafikdə göstəriləcək (və miqyasa daxil ediləcək) qiymətlər.
  const tradePrices = () => {
    const v = viewedTrade();
    if (v) return S.overlay && S.overlay.trade ? [v.entry, v.exit, v.sl, v.tp].filter(posNum) : [];
    const T = shownTrade();
    return T ? Object.keys(TRADE_FIELDS).map((k) => T[k]).filter(plausible) : [];
  };
  function tradeCalc(T) {
    const filled = Object.keys(TRADE_FIELDS).filter((k) => isNum(T[k]));
    if (!filled.length) return { empty: true };
    const far = filled.find((k) => !plausible(T[k]));
    if (far) return { field: far, far, error: `${TRADE_NAME[far]} cari qiymətdən (${px(curPrice())}) çox uzaqdır: rəqəmi yoxlayın.` };
    if (filled.length < 3) {
      return { field: Object.keys(TRADE_FIELDS).find((k) => !isNum(T[k])),
        hint: "Giriş, Stop Loss və Take Profit-in üçünü də yazın: zərər/mənfəət nisbəti onda hesablanacaq." };
    }
    if (T.tp === T.entry) return { field: "tp", error: "Take Profit girişlə eyni ola bilməz." };
    const long = isLong(T);
    if (long ? T.sl >= T.tp : T.sl <= T.tp) {
      return { field: "sl", error: long
        ? "TP girişdən yuxarıdadır, yəni alışdır: Stop Loss TP-dən aşağıda olmalıdır."
        : "TP girişdən aşağıdadır, yəni satışdır: Stop Loss TP-dən yuxarıda olmalıdır." };
    }
    if (!lotOk(T.lot)) {
      return { field: "lot", long, error: !isNum(T.lot)
        ? "Lotu yazın: brokerdə açdığınız həcm, məs. 0.01."
        : `Lot ${fmtLot(LOT_MIN)} ilə ${LOT_MAX} arasında, 0.01 addımla olmalıdır (məs. 0.13).` };
    }
    const sign = long ? 1 : -1;
    const risk = sign * (T.entry - T.sl); // müsbət: mümkün zərər; 0: stop girişdədir; mənfi: mənfəət qorunur
    const risk0 = posNum(T.risk0) ? T.risk0 : lossRisk(T);
    const reward = sign * (T.tp - T.entry);
    const p = curPrice();
    const move = sign * (p - T.entry);
    return {
      long, sign, risk, risk0, reward, ratio: risk > CENT ? reward / risk : null, p, move, lot: T.lot,
      R: risk0 ? move / risk0 : null, toSL: sign * (p - T.sl), toTP: sign * (T.tp - p),
      margin: (T.entry * T.lot * INST.lot_size) / LEVERAGE,
    };
  }
  function closedResult(t) {
    const sign = isLong(t) ? 1 : -1;
    const move = sign * (t.exit - t.entry);
    const lot = lotOf(t);
    return { long: sign > 0, move, lot, money: move * lot * INST.lot_size, R: t.risk0 ? move / t.risk0 : null };
  }
  function exitKind(t) {
    if (Math.abs(t.exit - t.tp) < CENT) return "TP-də";
    if (Math.abs(t.exit - t.sl) < CENT) return "stopda";
    return "əl ilə";
  }
  function drawTrade() {
    if (!S.series) return;
    for (const pl of S.tradeLines) S.series.candles.removePriceLine(pl);
    S.tradeLines = [];
    const T = shownTrade();
    // Sizin əməliyyatınız: qırıq xətlər, qiymətləri sağ şkalada (yazısız: şkalada yalnız qiymət və sizin xətləriniz var).
    const add = (price, color) => {
      if (plausible(price)) {
        S.tradeLines.push(S.series.candles.createPriceLine({
          price, color, title: "", lineStyle: LC.LineStyle.LargeDashed, lineWidth: 1, axisLabelVisible: true,
        }));
      }
    };
    if (T) {
      add(T.entry, C.parchment);
      add(T.sl, C.sell);
      add(T.tp, C.buy);
    }
    S.overlay.setTrade(closedGeom());
    renderTradeView();
    renderLegend();
    if (S.chart) S.chart.priceScale("right").applyOptions({ autoScale: true });
  }

  // ---------- bağlanmış əməliyyat qrafikdə ----------
  // Tarixçədə sətrə basanda: giriş və çıxış nöqtələri, aralarındakı yol və planın SL/TP sahəsi.
  // Vaxtlar əməliyyatın sayta yazıldığı (added) və bağlandığı (closed) andır.
  const TRADE_TFS = ["M1", "M5", "M15", "M30", "H1", "H4", "D1"];
  const isoSec = (iso) => { const v = typeof iso === "string" ? Date.parse(iso) : NaN; return Number.isFinite(v) ? v / 1000 : null; };
  function viewedTrade() {
    if (!S.viewTrade) return null;
    const t = findTrade(S.viewTrade);
    return t && t.closed ? t : null;
  }
  // Giriş və çıxış şamlarının sırası bu taymfreymin qrafikində; giriş vaxtı yazılmayıbsa i0 null-dur.
  function tradeSpan(t, tf) {
    const t1 = isoSec(t.closed);
    if (t1 === null || !S.candles || !S.candles[tf]) return null;
    const bars = barsFor(tf);
    if (!bars.length) return null;
    const t0 = isoSec(t.added);
    const i1 = barAt(bars, tf, t1);
    const i0 = t0 !== null && t0 <= t1 ? barAt(bars, tf, t0) : null;
    if (i1 < 0 || i0 === -1) return null;
    const n = bars.length;
    const per = PERIOD_S[tf] || (n > 1 ? bars[n - 1].time - bars[n - 2].time : 86400);
    return { i0, i1, after: t1 >= bars[n - 1].time + per };
  }
  const tradeTF = (t) => pickTradeTF(TRADE_TFS.map((tf) => [tf, tradeSpan(t, tf)]));
  function closedGeom() {
    const t = viewedTrade();
    const sp = t ? tradeSpan(t, S.tf) : null;
    if (!sp) return null;
    const r = closedResult(t);
    return { ...sp, entry: t.entry, exit: t.exit, sl: t.sl, tp: t.tp, money: r.money,
      risky: (r.long ? 1 : -1) * (t.entry - t.sl) > CENT,
      color: r.move > CENT ? C.buy : r.move < -CENT ? C.sell : C.neutral };
  }
  // Göstərilən əməliyyatın girişindəki dəstək/müqavimət (bu taymfreymin şamları ilə).
  function tradeLevels() {
    const t = viewedTrade();
    const sp = t ? tradeSpan(t, S.tf) : null;
    if (!sp) return null;
    return levelsAt(barsFor(S.tf), sp.i0 ?? sp.i1, ["D1", "W1", "MN"].includes(S.tf) ? 2 : 3, t.entry);
  }
  // Əməliyyat qrafikin ortasında: hər tərəfdə müddətinin 60%-i qədər (ən azı 14 şam) boş yer, yazılar sığsın.
  function focusTrade() {
    const g = S.overlay && S.overlay.trade;
    if (!g || !S.chart) return;
    const a = g.i0 ?? g.i1;
    const pad = Math.max(14, Math.ceil((g.i1 - a) * 0.6));
    S.chart.timeScale().setVisibleLogicalRange({ from: a - pad, to: g.i1 + pad });
  }
  // Qrafikin üstündəki zolaq: göstərilən əməliyyatın xülasəsi və "Qrafikdən götür".
  function renderTradeView() {
    const box = $("trade-view");
    const t = viewedTrade();
    box.hidden = !t || S.view !== "bot";
    if (!t) { fill(box); return; }
    const r = closedResult(t);
    const g = S.overlay && S.overlay.trade;
    const t0 = isoSec(t.added), t1 = isoSec(t.closed);
    const fit = g ? null : tradeTF(t);
    box.classList.toggle("is-short", !r.long);
    const note = !g
      ? [`${S.tf} qrafikində bu əməliyyatın vaxtı yoxdur. `,
        fit ? h("button", { type: "button", class: "linkbtn", onclick: () => setTF(fit) }, `${fit} qrafikinə keç`) : null]
      : g.after ? "Çıxış anı qrafikdəki son şamdan sonradır: nöqtə son şamın üstündədir." : null;
    fill(box,
      h("div", { class: "tradeview__text" },
        h("p", { class: "tradeview__title" },
          h("span", { class: r.long ? "is-buy" : "is-sell" }, r.long ? "Alış" : "Satış"),
          ` ${fmtLot(r.lot)} lot, çıxış ${exitKind(t)}: `,
          h("span", { class: resCls(r.move) }, `${signed(r.money, 2)}$`),
          r.R !== null ? h("small", {}, ` ${signed(r.R, 2)}R`) : null),
        h("p", { class: "tradeview__time" }, t0 !== null && t0 <= t1
          ? `${when(t.added)} → ${when(t.closed)}, ${tradeDur(t1 - t0)}. ${S.tf} qrafiki.`
          : `Bağlanıb: ${when(t.closed)}, açılış vaxtı yazılmayıb. ${S.tf} qrafiki.`),
        note ? h("p", { class: "tradeview__note" }, note) : null,
        h("p", { class: "tradeview__note" },
          "Nöqtələrin vaxtı əməliyyatı sayta yazdığınız və bağladığınız andır. Səviyyələr giriş anına qədərki şamlarla hesablanıb.")),
      h("button", { type: "button", class: "runbar__ghost", onclick: () => endView({ back: true }) }, "Qrafikdən götür"));
  }
  // Tarixçədəki sətrə basanda. Eyni sətrə yenidən basmaq göstərməni bağlayır.
  function showClosed(id) {
    if (S.viewTrade === id) { endView({ back: true }); return; }
    const t = findTrade(id);
    if (!t || !t.closed || !S.latest || !S.candles) return;
    if (!S.viewTrade) S.viewFrom = { tf: S.tf, view: S.view };
    S.viewTrade = id;
    if (S.selTrade || S.closing) { S.selTrade = null; S.closing = null; renderTrades({ force: true }); }
    S.view = "bot"; // seçim yadda saxlanmır: göstərmə bağlananda əvvəlki görünüş qayıdır
    const hidden = $("chart").hidden;
    const tf = tradeTF(t);
    if (tf && tf !== S.tf) setTF(tf);
    else { renderView(); renderChart(); }
    // Gizli qrafik görünəndə ölçüsünü sonra alır: əməliyyata yenidən fokuslanırıq.
    if (hidden) requestAnimationFrame(() => { if (viewedTrade()) renderChart(); });
    renderTradeLog();
    const box = $("trade-view");
    const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
    box.focus({ preventScroll: true });
    box.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  }
  // Göstərməni bağlayır: əvvəlki taymfreym və görünüş qayıdır. back: fokus tarixçədəki sətrə qayıdır.
  function endView({ back = false } = {}) {
    const id = S.viewTrade;
    if (!id) return;
    const from = S.viewFrom;
    S.viewTrade = null;
    S.viewFrom = null;
    if (from) S.view = from.view;
    const hidden = $("chart").hidden;
    if (from && from.tf !== S.tf && S.candles && S.candles[from.tf]) setTF(from.tf);
    else { renderView(); if (S.chart) renderChart(); }
    if (hidden && S.view === "bot") requestAnimationFrame(renderChart);
    renderTradeLog();
    if (!back) return;
    const row = [...$("mt-hist-body").querySelectorAll("[data-tid]")].find((x) => x.dataset.tid === id);
    const btn = row && row.querySelector(".mthist__show");
    if (btn) btn.focus();
  }
  // Zərər ← giriş → mənfəət şkalası: solda SL, sağda TP, qızılı nöqtə cari qiymət.
  // Stop girişdə və ya mənfəətdədirsə, bütün şkala mənfəət tərəfidir.
  function tradeBar(c, T) {
    const whole = c.sign * (T.tp - T.sl);
    const at = (x) => `${Math.min(100, Math.max(0, (x / whole) * 100)).toFixed(1)}%`;
    const lossy = c.risk > CENT;
    const entryAt = lossy ? at(c.risk) : "0%";
    return h("div", { class: "mtbar", "aria-hidden": "true" },
      h("div", { class: "mtbar__track" },
        lossy ? h("span", { class: "mtbar__loss", style: `width:${entryAt}` }) : null,
        h("span", { class: "mtbar__gain", style: `left:${entryAt}` + (lossy ? "" : ";border-radius:3px") }),
        lossy ? h("span", { class: "mtbar__entry", style: `left:${entryAt}` }) : null,
        h("span", { class: "mtbar__now", style: `left:${at(c.toSL)}` })),
      h("div", { class: "mtbar__labels" },
        h("span", {}, `SL ${px(T.sl)}`), h("span", {}, `TP ${px(T.tp)}`)));
  }
  // ---------- əməliyyat izləyicisi: son analiz əməliyyatın planını pozurmu ----------
  // Qərar üslubun giriş TF-inin bağlanmış şamlarına görədir; daha kiçik TF-lərin dönməsi səs-küydür.
  const TF_ORDER = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN"];
  const TF_HOURS = { M15: 0.25, M30: 0.5, H1: 1, H4: 4, D1: 24, W1: 168 };
  const CADENCE = { M15: "15 dəqiqədən bir", H1: "saatda bir", H4: "4 saatda bir", D1: "gündə bir" };
  const tfOf = (name) => (S.latest.timeframes || []).find((t) => t.tf === name && t.ok) || null;
  // İdeya kartında lot seçici: lotu azaldıb-artırdıqca stop, TP1, TP2 və marja dollarla dərhal yenilənir.
  // Başlanğıc dəyər 0.01-dir (qızılda standart lot). Seçim kart yenidən qurulanda qalır,
  // səhifə yenilənəndə 0.01-ə qayıdır; kartdan "Əməliyyat əlavə et" basılanda formaya keçir.
  S.ideaLots = {}; // ideya açarı → xanada yazılan mətn
  const ideaKey = (s) => `${s.horizon_key}:${s.direction}`;
  function ideaLotOf(s) {
    const raw = S.ideaLots[ideaKey(s)];
    if (raw === undefined) return LOT_MIN;
    const v = parseFloat(raw);
    return lotOk(v) ? v : null;
  }
  function ideaLot(s) {
    const key = ideaKey(s);
    const id = `il-${s.horizon_key}-${s.direction === "ALIŞ" ? "buy" : "sell"}`;
    const mid = (s.entry_low + s.entry_high) / 2;
    const input = h("input", { type: "number", id, class: "lotpick__in", inputmode: "decimal", min: String(LOT_MIN), max: String(LOT_MAX),
      step: "0.01", autocomplete: "off", value: key in S.ideaLots ? S.ideaLots[key] : fmtLot(LOT_MIN), "aria-describedby": `${id}-out` });
    const val = (dd) => h("dd", {}, dd);
    const cells = { sl: val(""), tp1: val(""), tp2: val(""), margin: val(""), step: val("") };
    const out = h("dl", { class: "lotpick__out", id: `${id}-out` },
      h("div", {}, h("dt", {}, "Stop"), cells.sl), h("div", {}, h("dt", {}, "TP1"), cells.tp1), h("div", {}, h("dt", {}, "TP2"), cells.tp2),
      h("div", {}, h("dt", {}, `Marja, 1:${LEVERAGE}`), cells.margin),
      h("div", {}, h("dt", {}, PIP ? "1 pip" : `1$ tərpəniş`), cells.step));
    const err = h("p", { class: "lotpick__err", hidden: true }, `Lot ${fmtLot(LOT_MIN)} ilə ${LOT_MAX} arasında, 0.01 addımla yazılır.`);
    const reset = h("button", { type: "button", class: "linkbtn lotpick__reset", onclick: () => { set(fmtLot(LOT_MIN)); input.focus(); } },
      "0.01-ə qaytar");
    const upd = () => {
      const lot = ideaLotOf(s);
      err.hidden = lot !== null;
      const money = (d, sign) => (lot === null ? "—" : `${sign}${usd(d, lot)}$`);
      cells.sl.textContent = money(s.risk, "−");
      cells.sl.className = "is-sell";
      cells.tp1.textContent = money(Math.abs(s.tp1 - mid), "+");
      cells.tp1.className = "is-buy";
      cells.tp2.textContent = money(Math.abs(s.tp2 - mid), "+");
      cells.tp2.className = "is-buy";
      cells.margin.textContent = lot === null ? "—" : `${((mid * lot * INST.lot_size) / LEVERAGE).toFixed(2)}$`;
      cells.step.textContent = money(PIP || 1, "");
      reset.hidden = lot !== null && Math.abs(lot - LOT_MIN) < 1e-9;
    };
    const set = (v) => { input.value = v; S.ideaLots[key] = v; upd(); };
    const nudge = (d) => {
      const cur = ideaLotOf(s);
      set(fmtLot(Math.min(LOT_MAX, Math.max(LOT_MIN, roundLot((cur === null ? LOT_MIN : cur) + d)))));
    };
    input.addEventListener("input", () => { S.ideaLots[key] = input.value; upd(); });
    upd();
    const note = "Qızılda standart lot 0.01-dir. Lotu dəyişin: stop, TP və marja həmin lotla hesablanır.";
    return h("div", { class: "lotpick" },
      h("div", { class: "lotpick__row" },
        h("label", { for: id, class: "lotpick__label" }, "Lot"),
        h("div", { class: "lotpick__step" },
          h("button", { type: "button", class: "lotpick__btn", "aria-label": "Lotu 0.01 azalt", onclick: () => nudge(-0.01) }, "−"),
          input,
          h("button", { type: "button", class: "lotpick__btn", "aria-label": "Lotu 0.01 artır", onclick: () => nudge(0.01) }, "+")),
        h("p", { class: "lotpick__note" }, note, " ", reset)),
      err, out);
  }
  function tradeStyles() { return (S.latest.horizons || []).filter((x) => x && x.key && x.setup_tf); }
  function tradeStyle(long, key) {
    const all = tradeStyles();
    const saved = all.find((x) => x.key === key);
    if (saved) return saved;
    // Seçilməyibsə: əməliyyat istiqamətində ideya olan ilk üslub, yoxdursa Intraday.
    const idea = (S.latest.setups || []).find((x) => (x.direction === "ALIŞ") === long);
    return all.find((x) => idea && x.key === idea.horizon_key) || all.find((x) => x.key === "intraday") || all[0] || null;
  }
  function tradeWatch(T, c) {
    const L = S.latest;
    const hz = tradeStyle(c.long, T.style);
    if (!hz) return null;
    const s = c.long ? 1 : -1;
    const dir = c.long ? "alış" : "satış";
    const tf = hz.setup_tf;
    const bad = [], warn = [], good = [];
    if (c.toSL <= 0) bad.push("Qiymət stop səviyyənizi keçib.");
    else if (c.risk0 && c.toSL < 0.3 * c.risk0) warn.push(`Qiymət stopa yaxındır: ${dist(c.toSL)} qalır.`);
    const ideas = (L.setups || []).filter((x) => x.horizon_key === hz.key);
    const opp = ideas.find((x) => (x.direction === "ALIŞ") !== c.long);
    if (opp) bad.push(`Bot ${hz.name} üçün indi əks ideya verir (${c.long ? "satış" : "alış"}): qrup əleyhinə dönüb və razılaşıb.`);
    else if (ideas.length) good.push(`Bot ${hz.name} üçün də ${dir} ideyası verir.`);
    if (!opp) {
      const g = s * hz.score;
      if (g <= -15) warn.push(`${hz.name} qrupunun balı əleyhinədir (${signed(hz.score)}), amma əks ideya üçün hələ zəifdir.`);
      else if (g >= 15) good.push(`${hz.name} qrupu ${dir} tərəfdədir (${signed(hz.score)}).`);
      else good.push(`${hz.name} qrupu neytraldır (${signed(hz.score)}): plan pozulmayıb.`);
    }
    const t = tfOf(tf);
    if (t) {
      const st = t.structure || {};
      if (st.bos === (c.long ? "aşağı" : "yuxarı")) {
        const lvl = c.long ? st.last_low : st.last_high;
        bad.push(`${tf}-də bağlanmış şam strukturu ${c.long ? "aşağı" : "yuxarı"} qırıb${isNum(lvl) ? ` (son ${c.long ? "dib" : "zirvə"} ${px(lvl)})` : ""}.`);
      } else if (st.bos === (c.long ? "yuxarı" : "aşağı")) good.push(`${tf} strukturu ${dir} tərəfə qırılıb.`);
      const sup = t.metrics && t.metrics.supertrend;
      if (isNum(sup) && isNum(t.close)) {
        if (s * (t.close - sup) < 0) warn.push(`${tf} bağlanışı (${px(t.close)}) Supertrend-in (${px(sup)}) əks tərəfindədir.`);
        else good.push(`${tf} bağlanışı Supertrend-in (${px(sup)}) ${dir} tərəfindədir.`);
      }
      if (s * t.score <= -15) warn.push(`${tf} balı əleyhinədir (${signed(t.score)}).`);
    }
    const rule = ((L.setup_rules || {}).by_horizon || {})[hz.key] || {};
    const trend = rule.trend_tf ? tfOf(rule.trend_tf) : null;
    if (trend) {
      const lim = isNum(rule.trend_min) ? rule.trend_min : 15;
      const against = rule.trend_mode === "ema"
        ? isNum(trend.metrics && trend.metrics.ema50) && s * (trend.close - trend.metrics.ema50) < 0
        : s * trend.score <= -lim;
      if (against) warn.push(`${rule.trend_tf} trendi əleyhinədir: bu üslubun ideyaları ${rule.trend_tf} trendi ilə süzülür.`);
    }
    if (L.fundamental && L.fundamental.event_risk) warn.push(L.fundamental.event_risk);
    const ageH = (Date.now() - Date.parse(L.generated_utc)) / 3.6e6;
    const stale = marketOpen() && TF_HOURS[tf] && ageH > TF_HOURS[tf];
    const first = TF_ORDER.indexOf(hz.tfs && hz.tfs.length ? hz.tfs[0] : tf);
    const noise = (L.timeframes || []).filter((x) => x.ok && TF_ORDER.indexOf(x.tf) < first && s * x.score <= -15).map((x) => `${x.tf} (${signed(x.score)})`);
    const level = bad.length ? "bad" : warn.length ? "warn" : "ok";
    return { hz, tf, level, bad, warn, good, noise, stale, ageH };
  }
  const WATCH_TITLE = {
    ok: "Plan qüvvədədir",
    warn: "Diqqət: plan hələ pozulmayıb",
    bad: "Plan pozulub: çıxmağı düşünün",
  };
  function watchBlock(w) {
    const items = [...w.bad.map((t) => [false, t]), ...w.warn.map((t) => [null, t]), ...w.good.map((t) => [true, t])];
    const glyph = { true: ["✓", "is-ok"], false: ["✗", "is-no"], null: ["!", "is-warn"] };
    return h("div", { class: `mtwatch is-${w.level}` },
      h("p", { class: "mtwatch__title" }, WATCH_TITLE[w.level],
        h("small", {}, ` ${w.hz.name}, qərar ${w.tf} şamlarına görə; son analiz ${ago(S.latest.generated_utc)}`)),
      h("ul", { class: "checklist" }, items.map(([ok, text]) => h("li", {},
        h("span", { class: "mark " + glyph[ok][1], "aria-hidden": "true" }, glyph[ok][0]), h("span", {}, text)))),
      w.noise.length
        ? h("p", { class: "mtwatch__noise" }, `${w.noise.join(", ")} əleyhinə göstərir. Bu, ${w.hz.name} üçün səs-küydür: kiçik taymfreymlərin dönməsi planı dəyişmir.`)
        : null,
      h("p", { class: "note" }, w.stale
        ? `Son analizdən sonra ${w.tf} şamı bağlanıb: vəziyyəti yoxlamaq üçün "Yeni analiz et" düyməsini basın.`
        : w.level === "bad"
          ? "Bu, botun qaydalarına görə qiymətləndirmədir. Çıxmaq, stopu yaxınlaşdırmaq və ya saxlamaq qərarı sizindir."
          : `${w.hz.name} üçün analizi ${CADENCE[w.tf] || "giriş TF-inin hər şamından sonra"} yeniləmək kifayətdir. Aradakı tərpənişlərə görə əməliyyatı bağlamayın: stop sizi qoruyur.`));
  }
  // ---------- əməliyyat siyahısı, forma və tarixçə ----------
  const WATCH_SHORT = { ok: "Plan qüvvədədir", warn: "Diqqət", bad: "Plan pozulub" };
  function tradeState(c, w) {
    if (c.error) return { cls: "is-bad", text: "Rəqəmləri yoxlayın" };
    if (c.toSL <= 0) return { cls: "is-bad", text: "Stop keçilib" };
    if (c.toTP <= 0) return { cls: "is-ok", text: "TP keçilib" };
    return w ? { cls: "is-" + w.level, text: WATCH_SHORT[w.level] } : null;
  }
  function tradeNums(c) {
    const stop = c.risk > CENT
      ? h("div", {}, h("dt", {}, "Mümkün zərər"), h("dd", { class: "is-sell" }, `${usd(c.risk, c.lot)}$`))
      : c.risk < -CENT
        ? h("div", {}, h("dt", {}, "Stopda qorunur"), h("dd", { class: "is-buy" }, `+${usd(-c.risk, c.lot)}$`))
        : h("div", {}, h("dt", {}, "Stopda"), h("dd", {}, "0.00$", h("small", {}, " zərərsiz")));
    return h("dl", { class: "mytrade__nums" },
      h("div", {}, h("dt", {}, "İstiqamət"), h("dd", { class: c.long ? "is-buy" : "is-sell" }, c.long ? "Alış" : "Satış")),
      stop,
      h("div", {}, h("dt", {}, "Mümkün mənfəət"), h("dd", { class: "is-buy" }, `${usd(c.reward, c.lot)}$`)),
      c.ratio ? h("div", { class: "mytrade__ratio" }, h("dt", {}, "Zərər / mənfəət"), h("dd", {}, `1 : ${c.ratio.toFixed(2)}`)) : null,
      h("div", {}, h("dt", {}, "Hazırkı nəticə"), h("dd", { class: resCls(c.move) }, `${usdSigned(c.move, c.lot)}$`,
        c.R !== null ? h("small", {}, ` ${signed(c.R, 2)}R`) : null)),
      h("div", { title: `Əməliyyatı açmaq üçün hesabda bloklanan məbləğ (${fmtLot(c.lot)} lot, leverec 1:${LEVERAGE})` },
        h("dt", {}, `Marja, 1:${LEVERAGE}`), h("dd", {}, `${c.margin.toFixed(2)}$`)));
  }
  function announce(msg) {
    const el = $("mt-status");
    el.textContent = msg;
    clearTimeout(S.announceTimer);
    S.announceTimer = setTimeout(() => { el.textContent = ""; }, 8000);
  }
  function stored(ok, msg) {
    announce(ok ? msg : "Brauzer yaddaşa yazmağa icazə vermir: dəyişiklik səhifə yenilənənə qədər qalacaq.");
  }

  // Forma: yeni əməliyyat əlavə etmək və ya açıq əməliyyatı düzəltmək.
  function renderStyle() {
    const sel = $("mt-style");
    const all = tradeStyles();
    const c = tradeCalc(S.draft);
    const cur = tradeStyle(c.long !== undefined ? c.long : true, S.draft.style);
    if (sel.options.length !== all.length) {
      fill(sel, all.map((x) => h("option", { value: x.key }, `${x.name} (${x.setup_tf})`)));
    }
    if (cur) sel.value = cur.key;
  }
  function renderDraft(showErr = false) {
    if (!S.draft || !S.latest) return;
    renderStyle();
    const out = $("mt-out");
    const c = tradeCalc(S.draft);
    if (c.empty) {
      fill(out, h("p", { class: showErr ? "mytrade__error" : "muted" }, "Brokerdə açdığınız əməliyyatın giriş, SL və TP-sini yazın: xətlər qrafikdə dərhal görünəcək."));
      return;
    }
    if (c.hint) { fill(out, h("p", { class: showErr ? "mytrade__error" : "muted" }, c.hint)); return; }
    // Rəqəm hələ yazılırsa (məs. "369"), xəta yerinə gözləyirik; xanadan çıxanda xəta göstərilir.
    if (c.far && !showErr && document.activeElement === $(TRADE_FIELDS[c.far])) { fill(out, h("p", { class: "muted" }, "Rəqəmi tam yazın.")); return; }
    if (c.field === "lot" && !showErr && document.activeElement === $("mt-lot")) { fill(out, h("p", { class: "muted" }, "Lotu tam yazın.")); return; }
    if (c.error) { fill(out, h("p", { class: "mytrade__error" }, c.error)); return; }
    const warn = [];
    if (c.risk < -CENT) warn.push(`Stop girişdən ${c.long ? "yuxarıdadır" : "aşağıdadır"}: mənfəəti qoruyan stop kimi qəbul edilir. Səhvən belə yazmısınızsa, SL-i yoxlayın.`);
    else if (c.risk <= CENT) warn.push("Stop girişdədir: əməliyyat zərərsizdir.");
    if (c.toSL <= 0) warn.push("Qiymət artıq bu stopu keçib.");
    else if (c.toTP <= 0) warn.push("Qiymət artıq bu TP-ni keçib.");
    fill(out, tradeNums(c), warn.map((t) => h("p", { class: "mytrade__warn" }, t)));
  }
  function openForm(t, { scroll = "nearest" } = {}) {
    if (!S.latest) return; // analiz yoxdursa üslub və qiymət yoxlaması da yoxdur
    endView(); // forma açılanda qrafikdə yazılan rəqəmlər görünür
    const seed = t || S.draftSeed || {};
    if (!t) S.draftSeed = null;
    const num = (x) => (posNum(x) ? x : null);
    S.draft = { id: t ? t.id : null, entry: num(seed.entry), sl: num(seed.sl), tp: num(seed.tp),
      style: typeof seed.style === "string" ? seed.style : null, risk0: t ? t.risk0 : null };
    // Lot: düzəldiləndə əməliyyatınkı; yenidə ideya kartında seçilmiş lot, yoxdursa 0.01.
    const seedLot = !t && lotOk(seed.lot) ? seed.lot : null;
    S.draft.lot = t ? lotOf(t) : seedLot || LOT_MIN;
    S.closing = null;
    for (const [k, id] of Object.entries(TRADE_FIELDS)) $(id).value = isNum(S.draft[k]) ? String(S.draft[k]) : "";
    $("mt-lot").value = fmtLot(S.draft.lot);
    $("mt-form-title").textContent = t ? "Əməliyyatı düzəlt" : "Yeni əməliyyat";
    $("mt-save").textContent = t ? "Yadda saxla" : "Əlavə et";
    $("mytrade").hidden = false;
    $("mt-add").hidden = true;
    fill($("mt-out"));
    drawTrade();
    renderDraft();
    renderTrades({ force: true });
    showForm(scroll);
  }
  // Fokus dərhal verilir: telefonda klaviatura yalnız toxunuşun içində verilən fokusla açılır.
  function showForm(scroll) {
    $("mt-entry").focus({ preventScroll: true });
    requestAnimationFrame(() => {
      const reduce = matchMedia("(prefers-reduced-motion: reduce)").matches;
      $("mytrade").scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: scroll });
    });
  }
  function closeDraft({ focus = true } = {}) {
    if (!S.draft) return;
    const id = S.draft.id;
    S.draft = null;
    $("mytrade").hidden = true;
    $("mt-add").hidden = false;
    fill($("mt-out"));
    drawTrade();
    renderTrades({ force: true, focus: id && findTrade(id) ? id : null });
    if (focus && !(id && findTrade(id))) $("mt-add").focus();
  }
  function saveDraft() {
    const D = S.draft;
    const c = tradeCalc(D);
    if (c.empty || c.hint || c.error) {
      renderDraft(true);
      $(FIELD_ID[c.field || "entry"]).focus();
      return;
    }
    const style = $("mt-style").value || null;
    let t = D.id ? findTrade(D.id) : null;
    if (t) {
      Object.assign(t, { entry: D.entry, sl: D.sl, tp: D.tp, lot: roundLot(D.lot), style, upd: nowIso() });
      // Stop zərər tərəfindədirsə R onun məsafəsi ilə ölçülür; girişə/mənfəətə çəkiləndə əvvəlki risk qalır.
      const r = lossRisk(t);
      if (r) t.risk0 = r;
    } else {
      const at = nowIso();
      t = { id: newId(), pair: PAIR, entry: D.entry, sl: D.sl, tp: D.tp, lot: roundLot(D.lot), style, risk0: lossRisk(D), added: at, upd: at };
      S.trades.push(t);
    }
    S.selTrade = t.id;
    const ok = saveTrades();
    S.draft = null;
    $("mytrade").hidden = true;
    $("mt-add").hidden = false;
    fill($("mt-out"));
    drawTrade();
    renderTrades({ force: true, focus: t.id });
    stored(ok, D.id ? "Dəyişiklik yadda saxlandı." : "Əməliyyat əlavə edildi: xətləri qrafikdədir.");
  }

  // Açıq əməliyyatlar: hər biri bir sətir; seçilən açılır və xətləri qrafikdə görünür.
  function selectTrade(id) {
    if (id) endView();
    S.selTrade = id;
    if (S.closing && S.closing.id !== id) S.closing = null;
    drawTrade();
    renderTrades({ force: true, focus: id || S.lastToggled });
  }
  function startClose(id) {
    const t = findTrade(id);
    if (!t) return;
    const c = tradeCalc(t);
    const def = c.error ? null : c.toSL <= 0 ? t.sl : c.toTP <= 0 ? t.tp : Number(c.p.toFixed(DIGITS));
    S.closing = { id, exit: def === null ? "" : String(def) };
    renderTrades({ force: true });
    const el = $("mt-exit");
    if (el) { el.focus(); el.select(); }
  }
  function cancelClose(id) {
    S.closing = null;
    renderTrades({ force: true, focus: id, key: "close" });
  }
  function finishClose(id, input, err) {
    const t = findTrade(id);
    if (!t) return;
    const v = parseFloat(input.value);
    if (!posNum(v) || Math.abs(v - t.entry) > t.entry * TRADE_BAND) {
      err.textContent = posNum(v) ? "Çıxış qiyməti girişdən çox uzaqdır: rəqəmi yoxlayın." : "Brokerdə bağlandığı qiyməti yazın.";
      err.hidden = false;
      input.focus();
      return;
    }
    t.closed = nowIso();
    t.exit = v;
    t.upd = t.closed;
    S.closing = null;
    if (S.selTrade === id) S.selTrade = newestOpenId();
    const ok = saveTrades();
    drawTrade();
    renderTrades({ force: true });
    renderTradeLog();
    stored(ok, `Əməliyyat tarixçəyə köçürüldü: ${signed(closedResult(t).money, 2)}$.`);
    $("mt-hist-sum").focus();
  }
  function deleteTrade(id) {
    const t = findTrade(id);
    if (!t) return;
    const q = t.closed
      ? "Bu əməliyyat tarixçədən silinsin?"
      : "Bu əməliyyat silinsin? Tarixçəyə düşməyəcək. Brokerdə bağlanıbsa, \"Bağlandı\" düyməsini basın.";
    if (!confirm(q)) return;
    if (S.viewTrade === id) endView();
    S.trades = S.trades.filter((x) => x.id !== t.id);
    S.gone.push({ id, upd: nowIso() });
    if (S.closing && S.closing.id === id) S.closing = null;
    if (S.selTrade === id) S.selTrade = newestOpenId();
    const ok = saveTrades();
    drawTrade();
    renderTrades({ force: true });
    renderTradeLog();
    stored(ok, "Əməliyyat silindi.");
    (t.closed && !$("mt-history").hidden ? $("mt-hist-sum") : $("mt-add")).focus();
  }
  function closeForm(t) {
    const sign = isLong(t) ? 1 : -1;
    const input = h("input", { type: "number", id: "mt-exit", inputmode: "decimal", min: "0", step: "any", autocomplete: "off", value: S.closing.exit });
    const res = h("p", { class: "mtclose__res" });
    const err = h("p", { class: "mytrade__error", role: "alert", hidden: true });
    const upd = () => {
      S.closing.exit = input.value;
      err.hidden = true;
      const v = parseFloat(input.value);
      if (!posNum(v)) { fill(res); return; }
      const move = sign * (v - t.entry);
      fill(res, "Nəticə: ", h("strong", { class: resCls(move) }, `${usdSigned(move, lotOf(t))}$`), t.risk0 ? ` (${signed(move / t.risk0, 2)}R)` : null);
    };
    input.addEventListener("input", upd);
    upd();
    const chip = (label, price) => h("button", { type: "button", class: "mtchip",
      onclick: () => { input.value = String(price); upd(); input.focus(); } }, `${label} ${px(price)}`);
    return h("form", { class: "mtclose", novalidate: true,
      onsubmit: (e) => { e.preventDefault(); finishClose(t.id, input, err); },
      onkeydown: (e) => { if (e.key === "Escape") { e.preventDefault(); cancelClose(t.id); } } },
      h("label", { for: "mt-exit" }, "Brokerdə hansı qiymətə bağlandı?"),
      h("div", { class: "mtclose__row" }, input, chip("SL", t.sl), chip("TP", t.tp)),
      res, err,
      h("div", { class: "mytrade__actions" },
        h("button", { type: "submit", class: "mtbtn" }, "Tarixçəyə köçür"),
        h("button", { type: "button", class: "runbar__ghost", onclick: () => cancelClose(t.id) }, "Ləğv et")));
  }
  function tradeItem(t) {
    const c = tradeCalc(t);
    const long = isLong(t);
    const sel = t.id === S.selTrade;
    const w = !c.error && c.toTP > 0 ? tradeWatch(t, c) : null;
    const st = tradeState(c, w);
    const bodyId = `mtd-${t.id}`;
    const head = h("button", { type: "button", class: "mtitem__head", "data-k": "head",
      "aria-expanded": sel ? "true" : "false", "aria-controls": sel ? bodyId : null,
      onclick: () => { S.lastToggled = t.id; selectTrade(sel ? null : t.id); } },
      h("span", { class: "mtitem__dir " + (long ? "is-buy" : "is-sell") }, long ? "Alış" : "Satış"),
      h("span", { class: "mtitem__lv" }, h("span", {}, `Giriş ${px(t.entry)}`), h("span", {}, `SL ${px(t.sl)}`), h("span", {}, `TP ${px(t.tp)}`),
        h("span", {}, `${fmtLot(lotOf(t))} lot`)),
      h("span", { class: "mtitem__res " + (resCls(c.move) || "") }, c.error ? "" : `${usdSigned(c.move, c.lot)}$`,
        !c.error && c.R !== null ? h("small", {}, ` ${signed(c.R, 2)}R`) : null),
      h("span", { class: "mtitem__state " + (st ? st.cls : "") }, st ? st.text : ""));
    const li = h("li", { class: "mtitem " + (long ? "is-long" : "is-short") + (sel ? " is-sel" : ""), "data-tid": t.id }, head);
    if (!sel) return li;
    const closing = S.closing && S.closing.id === t.id;
    const hz = S.latest ? tradeStyle(long, t.style) : null;
    let body;
    if (c.error) body = [h("p", { class: "mytrade__error" }, c.error)];
    else {
      const state = c.toSL <= 0 ? "stop səviyyəsi keçilib."
        : c.toTP <= 0 ? "TP səviyyəsi keçilib."
          : `stopa ${dist(c.toSL)}, TP-yə ${dist(c.toTP)} qalır.`;
      body = [
        tradeNums(c),
        tradeBar(c, t),
        h("p", { class: "mytrade__live" }, `${priceLabel()} ${px(c.p)}: ${state}`),
        (c.toSL <= 0 || c.toTP <= 0) && !closing
          ? h("p", { class: "mytrade__warn" }, "Brokerdə bağlanıbsa, \"Bağlandı\" düyməsi ilə tarixçəyə köçürün.") : null,
        w ? watchBlock(w) : null,
      ];
    }
    li.append(h("div", { class: "mtitem__body", id: bodyId },
      body,
      h("p", { class: "mtitem__meta" }, `Əlavə edilib: ${when(t.added)}. Üslub: ${hz ? `${hz.name} (${hz.setup_tf})` : "—"}.`),
      closing ? closeForm(t) : h("div", { class: "mytrade__actions" },
        h("button", { type: "button", class: "mtbtn", "data-k": "close", onclick: () => startClose(t.id) }, "Bağlandı"),
        h("button", { type: "button", class: "runbar__ghost", "data-k": "edit", onclick: () => openForm(t, { scroll: "start" }) }, "Düzəlt"),
        h("button", { type: "button", class: "runbar__ghost", "data-k": "del", onclick: () => deleteTrade(t.id) }, "Sil"))));
    return li;
  }
  // Canlı qiymətlə hər dəfə yenidən qurulur; xanaya yazı yazılırsa, yeniləmə növbəti dəfəyə qalır.
  function renderTrades({ force = false, focus = null, key = "head" } = {}) {
    const box = $("mt-open");
    const a = document.activeElement;
    const inBox = !!a && box.contains(a);
    if (!force && inBox && a.tagName === "INPUT") return;
    if (!S.latest) return;
    let restore = null;
    if (inBox) {
      const li = a.closest("[data-tid]");
      if (li) restore = { id: li.dataset.tid, key: a.dataset.k || "head" };
    }
    if (focus) restore = { id: focus, key };
    const open = openTrades().slice().reverse(); // ən yenisi yuxarıda
    if (!open.length) {
      fill(box, S.draft ? null : h("p", { class: "muted" },
        "Açıq əməliyyat yoxdur. Brokerdə əməliyyat açanda \"Əməliyyat əlavə et\" düyməsi ilə giriş, SL və TP-ni yazın: xətlər qrafikdə görünəcək, bot planın pozulub-pozulmadığını izləyəcək."));
    } else {
      fill(box,
        open.length > 1 ? h("p", { class: "mytrade__note" }, `${open.length} açıq əməliyyat. Qrafikdə açdığınız sətrin xətləri görünür.`) : null,
        h("ul", { class: "mtlist" }, open.map(tradeItem)));
    }
    if (restore) {
      const li = [...box.querySelectorAll("[data-tid]")].find((x) => x.dataset.tid === restore.id);
      const el = li && (li.querySelector(`[data-k="${restore.key}"]`) || li.querySelector("[data-k=head]"));
      if (el) el.focus({ preventScroll: true });
    }
  }
  // Tarixçə: bağlanmış əməliyyatlar, ən yenisi yuxarıda. Qiymətdən asılı deyil, yalnız dəyişəndə qurulur.
  function histRow(t) {
    const r = closedResult(t);
    const hz = S.latest ? tradeStyles().find((x) => x.key === t.style) : null;
    const on = S.viewTrade === t.id;
    return h("li", { class: "mthist__row", "data-tid": t.id },
      // Sətrə basanda giriş və çıxış qrafikdə göstərilir (yenidən basanda götürülür).
      h("button", { type: "button", class: "mthist__show", "aria-pressed": String(on),
        title: on ? "Qrafikdən götür" : "Qrafikdə göstər", onclick: () => showClosed(t.id) },
        h("span", { class: "mthist__when" }, when(t.closed)),
        h("span", { class: "mthist__dir " + (r.long ? "is-buy" : "is-sell") }, r.long ? "Alış" : "Satış"),
        h("span", { class: "mthist__lv" }, `${px(t.entry)} → ${px(t.exit)}`, h("small", {}, ` ${exitKind(t)}${hz ? `, ${hz.name}` : ""}, ${fmtLot(r.lot)} lot`)),
        h("span", { class: "mthist__res " + (resCls(r.move) || "") }, `${signed(r.money, 2)}$`, r.R !== null ? h("small", {}, ` ${signed(r.R, 2)}R`) : null)),
      h("button", { type: "button", class: "mthist__del", "aria-label": `${when(t.closed)}, ${r.long ? "alış" : "satış"}: tarixçədən sil`,
        onclick: () => deleteTrade(t.id) }, "Sil"));
  }
  function renderTradeLog() {
    const det = $("mt-history");
    const closed = myTrades().filter((t) => t.closed).sort((a, b) => b.closed.localeCompare(a.closed));
    det.hidden = !closed.length;
    if (!closed.length) { fill($("mt-hist-body")); return; }
    const res = closed.map(closedResult);
    const sum = res.reduce((s, r) => s + r.money, 0); // dollarla: hər əməliyyat öz lotu ilə
    const wins = res.filter((r) => r.move > CENT).length;
    const losses = res.filter((r) => r.move < -CENT).length;
    const withR = res.filter((r) => r.R !== null);
    const sumR = withR.reduce((s, r) => s + r.R, 0);
    fill($("mt-hist-sum"), `Tarixçə: ${closed.length} bağlanmış əməliyyat, cəmi `, h("span", { class: moneyCls(sum) }, `${signed(sum, 2)}$`));
    const shown = S.histAll ? closed : closed.slice(0, HIST_SHOW);
    fill($("mt-hist-body"),
      h("dl", { class: "stats" },
        statBox("Bağlanmış", String(closed.length)),
        statBox("Mənfəətli / zərərli", `${wins} / ${losses}`),
        statBox("Cəmi nəticə", `${signed(sum, 2)}$`, moneyCls(sum), withR.length ? `${signed(sumR, 2)}R` : null)),
      h("p", { class: "mthist__hint" }, "Əməliyyata basın: giriş və çıxış nöqtələri qrafikdə göstəriləcək."),
      h("ol", { class: "mthist__list" }, shown.map(histRow)),
      closed.length > HIST_SHOW
        ? h("button", { type: "button", class: "linkbtn", onclick: () => { S.histAll = !S.histAll; renderTradeLog(); } },
          S.histAll ? `Yalnız son ${HIST_SHOW}-u göstər` : `Hamısını göstər (${closed.length})`)
        : null);
  }
  // Canlı qiymət və yeni analizlə çağırılır.
  function renderTrade() {
    renderDraft();
    renderTrades();
  }
  function bindTrade() {
    loadTrades();
    migrateOldTrade();
    S.selTrade = newestOpenId();
    for (const [k, id] of Object.entries(TRADE_FIELDS)) {
      const el = $(id);
      el.addEventListener("input", () => {
        if (!S.draft) return;
        endView();
        const v = parseFloat(el.value);
        S.draft[k] = v > 0 ? v : null;
        drawTrade();
        renderDraft();
      });
      el.addEventListener("blur", () => renderDraft());
    }
    $("mt-lot").addEventListener("input", (e) => {
      if (!S.draft) return;
      const v = parseFloat(e.target.value);
      S.draft.lot = isNum(v) ? v : null;
      renderDraft();
    });
    $("mt-lot").addEventListener("blur", () => renderDraft());
    $("mt-style").addEventListener("change", (e) => { if (S.draft) { S.draft.style = e.target.value; renderDraft(); } });
    $("mt-add").addEventListener("click", () => openForm(null));
    $("mt-cancel").addEventListener("click", () => closeDraft());
    $("mytrade").addEventListener("submit", (e) => { e.preventDefault(); saveDraft(); });
    $("mytrade").addEventListener("keydown", (e) => { if (e.key === "Escape") { e.preventDefault(); closeDraft(); } });
    // Başqa vərəqdə dəyişiklik olanda bu vərəq də yenilənir.
    addEventListener("storage", (e) => {
      if (e.key === ONLINE_KEY) return remoteOnline(e.newValue);
      if (e.key !== TRADES_KEY) return;
      loadTrades();
      refreshTrades(true);
    });
    renderTradeLog();
    renderTrade();
  }
  // Əməliyyatlar kənardan (başqa vərəq və ya başqa cihaz) dəyişəndə.
  function refreshTrades(force) {
    if (S.viewTrade && !viewedTrade()) endView(); // göstərilən əməliyyat başqa cihazda silinib
    const t = findTrade(S.selTrade);
    if (!t || t.closed) S.selTrade = newestOpenId();
    if (S.closing && !openTrades().some((x) => x.id === S.closing.id)) S.closing = null;
    drawTrade();
    renderTrades({ force }); // xanaya yazı yazılırsa, siyahı sonra yenilənir
    renderTradeLog();
    applyMode();
  }

  // ---------- cihazlar arası eyniləşdirmə ----------
  // Analiz kodu bu cihazda yazılıbsa: əməliyyatlar, tarixçə, qrafikin qatları və görünüşü saytın serverinə
  // (api/sync) göndərilir, server digər cihazların dəyişiklikləri ilə birləşdirib qaytarır.
  // Kod olmadan server heç nə vermir; kod yalnız saytın öz serverinə gedir.
  const SYNC_KEY = "goldbt.prefsUpd";
  const SYNC_DELAY_MS = 1500;          // ardıcıl dəyişikliklər bir sorğuda getsin
  const SYNC_EVERY_MS = 5 * 60 * 1000; // səhifə açıq qalanda
  const SYNC_TIMEOUT_MS = 20 * 1000;    // telefonda asılı qalan sorğu növbəti cəhdləri bağlamasın
  // Əlaqə alınmayanda özü yenidən cəhd edir: telefon arxa fondan qayıdanda və ya internet bir anlıq itəndə
  // ilk sorğu tez-tez alınmır. Xəta yalnız ardıcıl iki cəhd alınmayanda göstərilir.
  const SYNC_RETRY_MS = [3000, 10000, 30000, 60000, 120000];
  S.sync = { rev: 0, busy: false, again: false, timer: null, state: null, at: null, asking: false, fails: 0, retry: null, retryCode: "", why: "" };
  S.prefsUpd = null;
  try { S.prefsUpd = isoOr(localStorage.getItem(SYNC_KEY)); } catch { /* yaddaş bağlıdır */ }
  function localChanged() {
    S.sync.rev += 1;
    syncSoon();
  }
  function prefsChanged() {
    S.prefsUpd = nowIso();
    try { localStorage.setItem(SYNC_KEY, S.prefsUpd); } catch { /* yaddaş bağlıdır */ }
    localChanged();
  }
  function syncSoon() {
    if (!getCode()) return;
    clearTimeout(S.sync.timer);
    S.sync.timer = setTimeout(() => syncNow(), SYNC_DELAY_MS);
  }
  const localDoc = () => ({
    v: 2, trades: S.trades, gone: S.gone,
    prefs: { layers: S.layers, view: S.view, online: S.online, upd: S.prefsUpd },
  });
  async function syncNow(tryCode = "") {
    const code = tryCode || getCode();
    if (!code) return renderSync();
    if (S.sync.busy) { S.sync.again = true; return; }
    clearTimeout(S.sync.timer);
    S.sync.busy = true;
    renderSync();
    const rev = S.sync.rev;
    let b = null;
    let status = 0;
    const ctl = typeof AbortController === "function" ? new AbortController() : null;
    const stop = ctl ? setTimeout(() => ctl.abort(), SYNC_TIMEOUT_MS) : null;
    try {
      const r = await fetch("api/sync", {
        method: "POST", cache: "no-store", signal: ctl ? ctl.signal : undefined,
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code, doc: localDoc() }),
      });
      status = r.status;
      b = await r.json();
    } catch (err) {
      console.warn("api/sync:", status || (err && err.name) || err); // şəbəkə yoxdur, vaxt bitdi və ya cavab JSON deyil
    }
    clearTimeout(stop);
    S.sync.busy = false;
    const Y = S.sync;
    clearTimeout(Y.retry);
    const failed = !b || !(b.ok || ["bad_code", "locked", "not_configured"].includes(b.reason));
    if (!failed) Object.assign(Y, { fails: 0, retryCode: "" });
    if (b && b.ok) {
      if (tryCode) setCode(tryCode);
      Object.assign(Y, { state: "ok", at: Date.now(), asking: false });
      // Sorğu gedəndə burada yeni dəyişiklik olubsa, cavab köhnədir: yenisi göndərilir, cavabı o gətirəcək.
      if (rev === Y.rev) applyRemote(b.doc); else Y.again = true;
    } else if (b && b.reason === "bad_code") {
      if (!tryCode) setCode(""); // yadda saxlanan kod artıq keçmir (GitHub-da dəyişdirilib)
      Object.assign(Y, { state: "bad_code", asking: true });
    } else if (b && b.reason === "locked") {
      Object.assign(Y, { state: "locked", asking: false });
    } else if (b && b.reason === "not_configured") {
      Y.state = "unconfigured";
    } else {
      Y.fails += 1;
      Y.why = syncWhy(b, status);
      Y.state = Y.fails >= 2 ? "error" : "retry";
      Y.retryCode = tryCode; // yazılmış, hələ yoxlanılmamış kod da yenidən yoxlanılsın
      Y.retry = setTimeout(() => syncNow(Y.retryCode), SYNC_RETRY_MS[Math.min(Y.fails, SYNC_RETRY_MS.length) - 1]);
    }
    renderSync();
    if (tryCode && Y.state === "bad_code") { const el = $("mt-sync-code"); el.focus(); el.select(); }
    if (Y.again) { Y.again = false; syncSoon(); }
  }
  // Serverin cavabı bu cihazda göndərdiyimiz hər şeyi də ehtiva edir (birləşdirilmiş nəticədir).
  function applyRemote(doc) {
    if (!doc) return;
    const trades = (Array.isArray(doc.trades) ? doc.trades : []).map(cleanTrade).filter(Boolean);
    const gone = cleanGone(doc.gone);
    // Serverin qəbul etmədiyi (və silinməmiş) əməliyyat bu cihazda itməsin.
    const known = new Set([...trades, ...gone].map((x) => x.id));
    trades.push(...S.trades.filter((t) => !known.has(t.id)));
    if (JSON.stringify([trades, gone]) !== JSON.stringify([S.trades, S.gone])) {
      S.trades = trades;
      S.gone = gone;
      storeTrades();
      refreshTrades(false);
    }
    applyPrefs(doc.prefs);
  }
  function applyPrefs(p) {
    if (!p || typeof p !== "object") return;
    const layers = p.layers && typeof p.layers === "object" ? p.layers : {};
    let changed = false;
    for (const k of Object.keys(LAYER_DEFAULT)) {
      if (typeof layers[k] === "boolean" && layers[k] !== S.layers[k]) { S.layers[k] = layers[k]; changed = true; }
    }
    if (changed) {
      try { localStorage.setItem(LAYERS_KEY, JSON.stringify(S.layers)); } catch { /* yaddaş bağlıdır */ }
      applyLayers();
      if (S.latest) renderLegend();
    }
    if ((p.view === "bot" || p.view === "tv") && p.view !== S.view) {
      S.view = p.view;
      try { localStorage.setItem("goldbt.chart", S.view); } catch { /* yaddaş bağlıdır */ }
      if (S.latest) {
        renderView();
        if (S.view === "bot") requestAnimationFrame(renderChart);
      }
    }
    // Online alət: başqa cihazda dəyişibsə burada da dəyişir (siyahıda olmayan alət qəbul edilmir).
    if (typeof p.online === "string") remoteOnline(p.online);
    S.prefsUpd = isoOr(p.upd);
    try { if (S.prefsUpd) localStorage.setItem(SYNC_KEY, S.prefsUpd); } catch { /* yaddaş bağlıdır */ }
  }
  const clock = (ms) => new Date(ms).toLocaleTimeString("az-AZ", { hour: "2-digit", minute: "2-digit", hour12: false });
  // Xətanın səbəbi qısa və sadə dildə: istifadəçi nə baş verdiyini bilsin.
  function syncWhy(b, status) {
    if (!b && !status) return navigator.onLine === false ? "internet bağlantısı yoxdur" : "server vaxtında cavab vermədi";
    const why = { storage: "serverin yaddaşı cavab vermədi", busy: "eyni anda başqa cihaz yazırdı", too_large: "data çox böyükdür" };
    return (b && why[b.reason]) || `serverin cavabı ${status || "boşdur"}`;
  }
  function renderSync() {
    const Y = S.sync;
    const has = Boolean(getCode() || Y.retryCode);
    let text;
    let btn = null;
    let bad = false;
    if (Y.state === "locked") {
      text = LOCKED; bad = true;
    } else if (Y.state === "unconfigured") {
      text = "Cihazlar arası eyniləşdirmə serverdə hələ qurulmayıb: əməliyyatlar yalnız bu cihazda saxlanır.";
    } else if (!has) {
      text = "Əməliyyatlar hələ yalnız bu cihazdadır. Telefonda və kompüterdə eyni görmək üçün hər cihazda bir dəfə analiz kodunu yazın.";
      if (!Y.asking) btn = "Kodu yaz";
    } else if (Y.state === "error") {
      text = `Serverə qoşulmaq alınmadı: ${Y.why}. Dəyişikliklər bu cihazda saxlanıb, əlaqə bərpa olanda özü göndəriləcək.`;
      btn = "Yenidən cəhd et"; bad = true;
    } else if (Y.state === "retry") {
      text = "Serverə yenidən qoşulur…";
    } else if (Y.at) {
      text = `Bütün cihazlarınızda eynidir. Son eyniləşdirmə: ${clock(Y.at)}.`;
    } else {
      text = "Digər cihazlarla eyniləşdirilir…";
    }
    const el = $("mt-sync-text");
    el.textContent = text;
    el.classList.toggle("is-bad", bad);
    const b = $("mt-sync-btn");
    b.hidden = !btn;
    if (btn) b.textContent = btn;
    $("mt-sync-form").hidden = !Y.asking;
    $("mt-sync-err").hidden = Y.state !== "bad_code";
  }
  function bindSync() {
    $("mt-sync-btn").addEventListener("click", () => {
      if (getCode()) return syncNow();
      S.sync.asking = true;
      renderSync();
      $("mt-sync-code").focus();
    });
    $("mt-sync-form").addEventListener("submit", (e) => {
      e.preventDefault();
      const code = $("mt-sync-code").value.trim();
      if (code) syncNow(code);
    });
    $("mt-sync-cancel").addEventListener("click", () => {
      Object.assign(S.sync, { asking: false, state: S.sync.state === "bad_code" ? null : S.sync.state });
      renderSync();
      $("mt-sync-btn").focus();
    });
    setInterval(() => { if (!document.hidden && getCode()) syncNow(); }, SYNC_EVERY_MS);
    // İnternet qayıdanda gözləmədən göndərilir.
    window.addEventListener("online", () => { if (getCode() || S.sync.retryCode) syncNow(S.sync.retryCode); });
    renderSync();
    if (getCode()) syncNow();
  }

  // ---------- ümumi köməkçilər: R və göstərici qutusu ----------
  const r2 = (x) => (isNum(x) ? `${signed(x, 2)}R` : "—");
  function statBox(label, value, cls, small) {
    return h("div", {}, h("dt", {}, label), h("dd", { class: cls || null }, value, small ? h("small", {}, small) : null));
  }

  // ---------- keçmiş data yoxlaması ----------
  const fmtDay = (iso) => { const d = new Date(iso); return `${d.getUTCDate()} ${MON[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };
  function edgeText(c) {
    const s = c.summary;
    if (!isNum(s.base_up) || !isNum(s.buy_up) || !isNum(s.sell_down)) return null;
    const buyEdge = s.buy_up - s.base_up;
    const sellEdge = s.sell_down - (1 - s.base_up);
    let verdict;
    if (buyEdge >= 0.03 && sellEdge >= 0.03) verdict = "Bal burada faydalı siqnal verir.";
    else if (buyEdge < 0.02 && sellEdge < 0.02) verdict = "Bal burada adi haldan yaxşı nəticə vermir.";
    else verdict = "Nəticə qarışıqdır: üstünlük yalnız bir istiqamətdə var.";
    return h("p", { class: "bt__verdict" }, h("b", {}, `${c.tf}. `), verdict,
      ` Alış balından sonra ${s.step} ərzində qiymət ${pct(s.buy_up)} hallarda qalxıb (adi hal ${pct(s.base_up)}), ` +
      `satış balından sonra ${pct(s.sell_down)} hallarda düşüb (adi hal ${pct(1 - s.base_up)}).`);
  }
  function renderBacktest() {
    const box = $("backtest");
    const B = S.backtest;
    if (!B || !B.simulation) {
      fill(box, h("p", { class: "muted" }, "Yoxlama hələ aparılmayıb. İlk nəticələr həftəlik yoxlamadan sonra görünəcək."));
      return;
    }
    const sims = h("div", { class: "datatable-wrap" }, h("table", { class: "datatable" },
      h("caption", { class: "sr-only" }, "İdeya qaydalarının keçmiş nəticəsi"),
      h("thead", {}, h("tr", {}, ["Üslub", "Dövr", "İdeya", "TP1 payı", "Orta", "Cəmi", "Alış, orta", "Satış, orta"]
        .map((x, i) => h("th", { scope: "col", class: i === 1 ? "l" : null }, x)))),
      h("tbody", {}, B.simulation.map((m) => h("tr", {},
        h("td", {}, `${m.name} (${m.tf})`), h("td", { class: "l" }, m.from ? `${fmtDay(m.from)} – ${fmtDay(m.to)}` : "—"),
        h("td", {}, m.stats.closed), h("td", {}, pct(m.stats.win_rate)),
        h("td", { class: tone(m.stats.avg_r, 0.01) }, r2(m.stats.avg_r)),
        h("td", { class: tone(m.stats.total_r, 0.01) }, r2(m.stats.total_r)),
        h("td", { class: tone(m.long.avg_r, 0.01) }, m.long.closed ? `${r2(m.long.avg_r)} (${m.long.closed})` : "—"),
        h("td", { class: tone(m.short.avg_r, 0.01) }, m.short.closed ? `${r2(m.short.avg_r)} (${m.short.closed})` : "—"))))));

    const pausedRows = B.simulation.filter((m) => m.warned && m.clean && m.stats.closed).map((m) =>
      `${m.name}: fasilədə ${m.warned.closed} ideya, orta ${r2(m.warned.avg_r)}; qalanları ${m.clean.closed} ideya, orta ${r2(m.clean.avg_r)}.`);
    const pausedNote = pausedRows.length ? h("p", { class: "note" },
      "Stopdan sonrakı fasilədə verilən ideyalar (saytda xəbərdarlıqla göstərilir) cədvələ daxildir. Ayrıca: " + pausedRows.join(" ")) : null;

    const calib = B.calibration.map((c) => h("div", { class: "bt__tf" },
      edgeText(c),
      h("div", { class: "datatable-wrap" }, h("table", { class: "datatable" },
        h("caption", { class: "sr-only" }, `${c.tf} balı və sonrakı hərəkət`),
        h("thead", {}, h("tr", {},
          h("th", { scope: "col" }, `${c.tf} balı`), h("th", { scope: "col" }, "Hal"),
          c.steps.map((st) => h("th", { scope: "col" }, `Qalxıb, ${st}`)),
          h("th", { scope: "col" }, `Orta dəyişmə, ${c.steps[c.steps.length - 1]}`))),
        h("tbody", {}, c.rows.map((r) => h("tr", { class: r.label === "Hamısı" ? "is-total" : null },
          h("td", {}, r.label), h("td", {}, r.n),
          r.up.map((u) => h("td", {}, pct(u))),
          h("td", { class: tone(r.mean[r.mean.length - 1], 0.05) }, isNum(r.mean[r.mean.length - 1]) ? `${signed(r.mean[r.mean.length - 1], 2)}%` : "—"))))))));

    fill(box,
      h("h3", {}, "İdeya qaydaları keçmişdə"),
      h("p", { class: "note" }, `Qaydalar canlı botla eynidir: üslub balı ən azı ±${B.rules.min_score}, uyğunluq ${pct(B.rules.min_alignment)}, TP1 ${B.rules.tp1_r}R, TP2 ${B.rules.tp2_r}R. ` +
        styleRules(B.rules).join(" ") + (styleRules(B.rules).length ? " " : "") +
        "Dövr pulsuz planın verdiyi tarixçə ilə məhdudlaşır. Scalping üçün keçmiş data azdır, ona görə yoxlanmır."),
      sims,
      pausedNote,
      h("h3", {}, "Bal sonrakı hərəkəti nə qədər göstərir"),
      h("p", { class: "note" }, "\"Adi hal\" bütün barlar üzrə qalxma payıdır. Bal ondan nəzərəçarpacaq dərəcədə yaxşı deyilsə, siqnalın üstünlüyü yoxdur."),
      calib,
      h("p", { class: "note" }, `Yoxlanıb: ${when(B.generated_utc)}.`));
  }

  // ---------- fundamental ----------
  function safeLink(url) {
    try { const u = new URL(url); return u.protocol === "https:" ? u.href : null; } catch { return null; }
  }
  function renderMacro() {
    const f = S.latest.fundamental;
    fill($("fund-score"),
      h("strong", { class: tone(f.score) }, isNum(f.score) ? signed(f.score) : "—"),
      h("span", { class: "muted" }, isNum(f.score) ? f.label : f.note ? f.label || "Hesablanmır" : "Bu keçiddə fundamental data yoxdur"));
    const fnote = $("fund-note");
    fnote.hidden = !f.note;
    fnote.textContent = f.note || "";
    fill($("components"), f.components.map((c) =>
      h("li", {}, h("span", { class: "c__name" }, c.name), h("span", { class: "c__val" }, c.value), h("span", { class: "c__note" }, c.note), mini(c.score))));
    const err = $("fund-errors");
    err.hidden = !f.errors.length;
    err.textContent = f.errors.length ? "Alınmayan data: " + f.errors.join("; ") + "." : "";
    const calNote = $("calendar-note");
    calNote.hidden = !f.calendar_note;
    calNote.textContent = f.calendar_note || "";

    const evs = [
      ...f.recent.map((e) => ({ ...e, past: true })),
      ...f.upcoming.map((e) => ({ ...e, past: false })),
    ];
    fill($("calendar"), evs.length ? evs.map((e) => {
      const vals = [];
      if (e.actual) vals.push(`faktiki ${e.actual}`);
      if (e.forecast) vals.push(`proqnoz ${e.forecast}`);
      if (e.previous) vals.push(`əvvəlki ${e.previous}`);
      const soon = !e.past ? inHours(e.time) : null;
      return h("li", { class: e.past ? "past" : null },
        h("span", { class: "when" }, when(e.time)), evTitle(e),
        h("span", { class: "vals" }, [soon, ...vals].filter(Boolean).join(", ") || (e.past ? "keçib" : "")));
    }) : h("li", { class: "muted" }, `Son 24 və növbəti 48 saatda ${regions()} üzrə yüksək təsirli xəbər yoxdur.`));

    fill($("news"), S.latest.headlines.length ? S.latest.headlines.map((n) => {
      const link = safeLink(n.link);
      return h("li", {},
        link ? h("a", { href: link, target: "_blank", rel: "noopener noreferrer nofollow", dir: "auto" }, n.title) : h("span", { dir: "auto" }, n.title),
        h("span", { class: "src", dir: "auto" }, [n.source, n.time ? ago(n.time) : null].filter(Boolean).join(", ")));
    }) : h("li", { class: "muted" }, "Başlıq alınmadı."));
  }

  // ---------- pivotlar ----------
  function renderPivots() {
    const P = S.latest.pivots;
    const cols = Object.keys(P);
    if (!cols.length) { fill($("pivots"), h("p", { class: "muted" }, "Pivot hesablanmadı.")); return; }
    const price = S.latest.price;
    const near = {};
    for (const c of cols) {
      near[c] = Object.entries(P[c]).sort((a, b) => Math.abs(a[1] - price) - Math.abs(b[1] - price))[0][0];
    }
    const rows = ["R3", "R2", "R1", "P", "S1", "S2", "S3"];
    fill($("pivots"), h("table", {},
      h("caption", { class: "sr-only" }, "Klassik pivot səviyyələri"),
      h("thead", {}, h("tr", {}, h("th", { scope: "col" }, "Səviyyə"), cols.map((c) => h("th", { scope: "col" }, c)))),
      h("tbody", {}, rows.map((r) => h("tr", { class: r[0] === "R" ? "r" : r[0] === "S" ? "s" : "p" },
        h("td", {}, r), cols.map((c) => h("td", { class: near[c] === r ? "near" : null, title: near[c] === r ? "Cari qiymətə ən yaxın" : null }, px(P[c][r]))))))),
    h("p", { class: "note" }, `Sarı rəqəm: cari qiymətə (${px(price)}) ən yaxın səviyyə. Pivotlar son bağlanmış gün, həftə və ay üzrə hesablanır.`));
  }

  // ---------- AI şərhi ----------
  // Bölmə yalnız şərh olanda görünür (ANTHROPIC_API_KEY GitHub Secrets-də olanda); yoxdursa gizlidir.
  function renderCommentary() {
    const c = S.latest.commentary;
    const box = $("commentary");
    const has = Boolean(c && c.text);
    $("ai-block").hidden = !has;
    if (!has) { fill(box); return; }
    const paras = c.text.replace(/<[^>]+>/g, "").split(/\n\s*\n/).map((p) => p.trim()).filter(Boolean);
    fill(box, paras.map((p) => h("p", { style: "white-space:pre-line" }, p)),
      h("p", { class: "commentary__meta" }, `Yazıldı ${when(c.generated_utc)} (${ago(c.generated_utc)}). Rəqəmlər o anın analizinə aiddir.`));
  }

  // ---------- tarixçə ----------
  function renderHistory() {
    const el = $("history");
    const pts = (S.history || []).filter((p) => isNum(p.bias));
    if (pts.length < 2) {
      if (S.hist) { S.hist.remove(); S.hist = null; }
      fill(el, h("p", { class: "muted", style: "padding:1.5rem" }, "Tarixçə hər analizdə yığılır: analiz olunan hər saat üçün bir nöqtə. Bir neçə fərqli saatda analiz etdikdən sonra burada xətt görünəcək."));
      return;
    }
    if (!S.hist) {
      el.replaceChildren();
      const chart = chartBase(el, { leftPriceScale: { visible: true, borderColor: C.rule }, timeScale: { borderColor: C.rule, timeVisible: true } });
      S.hist = {
        chart,
        bias: chart.addSeries(LC.BaselineSeries, {
          baseValue: { type: "price", price: 0 },
          topLineColor: C.buy, topFillColor1: "rgba(77,184,154,0.30)", topFillColor2: "rgba(77,184,154,0.03)",
          bottomLineColor: C.sell, bottomFillColor1: "rgba(217,89,107,0.03)", bottomFillColor2: "rgba(217,89,107,0.30)",
          lineWidth: 2, priceFormat: { type: "price", precision: 0, minMove: 1 },
        }),
        price: chart.addSeries(LC.LineSeries, { priceScaleId: "left", color: C.gold, lineWidth: 1, priceLineVisible: false, priceFormat: priceFormat() }),
      };
    }
    const tt = (iso) => tzShift(Math.floor(new Date(iso).getTime() / 1000));
    S.hist.bias.setData(pts.map((p) => ({ time: tt(p.t), value: p.bias })));
    S.hist.price.setData(pts.filter((p) => isNum(p.price)).map((p) => ({ time: tt(p.t), value: p.price })));
    S.hist.chart.timeScale().fitContent();
  }

  // ---------- bölmələr: qrafikin üstündəki tablar ----------
  // Qrafik tabı əsasdır: səhifə həmişə onunla açılır, başqa bölməyə yalnız ünvandakı # ilə (məs. #ideyalar).
  const PANELS = ["qrafik", "ideyalar", "fundamental", "yoxlama"];
  try { localStorage.removeItem("goldbt.tab"); } catch { /* yaddaş bağlıdır */ }
  function initialPanel() {
    const hash = location.hash.slice(1);
    return PANELS.includes(hash) ? hash : "qrafik";
  }
  function setPanel(name, { init = false } = {}) {
    if (!PANELS.includes(name)) return;
    const changed = S.panel !== name;
    S.panel = name;
    for (const p of PANELS) {
      const on = p === name;
      const tab = $("t-" + p);
      tab.setAttribute("aria-selected", String(on));
      tab.tabIndex = on ? 0 : -1;
      $("p-" + p).hidden = !on;
    }
    const url = new URL(location.href);
    url.hash = name === "qrafik" ? "" : name;
    history.replaceState(null, "", url);
    // Tab zolağı ekrandan yuxarıda qalıbsa, yeni bölmə zolaqdan başlayaraq görünsün.
    const bar = $("sections");
    const top = bar.getBoundingClientRect().top;
    if (!init && changed && top < 0) scrollTo({ top: scrollY + top, behavior: "auto" });
    // Mobildə aktiv tab zolaqda görünən yerə sürüşsün (səhifə yerində qalır).
    const list = $("sec-tabs");
    const lr = list.getBoundingClientRect();
    const tr = $("t-" + name).getBoundingClientRect();
    if (tr.left < lr.left) list.scrollLeft -= lr.left - tr.left + 16;
    else if (tr.right > lr.right) list.scrollLeft += tr.right - lr.right + 16;
    if (!changed || name !== "qrafik") return;
    // Gizli bölmədə qurulmuş qrafiklər görünəndə ölçü alır: son barlara yenidən fokuslanırıq.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (!S.latest) return;
      if (S.view === "bot" && S.chart) renderChart();
      if (S.hist) S.hist.chart.timeScale().fitContent();
    }));
  }
  // İdeya kartındakı keçid: Qrafik bölməsində "Əməliyyat əlavə et" formasını açır.
  // Formada kartın üslubu və kartda seçilmiş lot olur.
  function openTradeForm(s) {
    setPanel("qrafik");
    if (S.draft) { showForm("start"); return; } // forma artıq açıqdır: yazılanlar itmir
    if (s && s.horizon_key) S.draftSeed = { style: s.horizon_key, lot: ideaLotOf(s) };
    openForm(null, { scroll: "start" });
  }
  function bindPanels() {
    for (const p of PANELS) $("t-" + p).addEventListener("click", () => setPanel(p));
    $("sec-tabs").addEventListener("keydown", (e) => {
      const i = PANELS.indexOf(S.panel);
      const j = { ArrowRight: (i + 1) % PANELS.length, ArrowLeft: (i - 1 + PANELS.length) % PANELS.length, Home: 0, End: PANELS.length - 1 }[e.key];
      if (j === undefined) return;
      e.preventDefault();
      setPanel(PANELS[j]);
      $("t-" + PANELS[j]).focus();
    });
    addEventListener("hashchange", () => setPanel(initialPanel()));
    setPanel(initialPanel(), { init: true });
  }

  // ---------- yükləmə ----------
  function renderAll() {
    if (!S.draft) $("mt-add").hidden = false;
    renderPlaceholders();
    renderStatus();
    renderModebar(); // offline zolağında son analizin vaxtı var
    renderHero();
    renderHorizons();
    renderIdeas();
    renderMacro();
    renderPivots();
    renderCommentary();
    renderHistory();
    renderBacktest();
    renderRun();
    renderTrade();
    renderTradeLog(); // üslub adları analizdən gəlir
    const want = new URL(location.href).searchParams.get("tf");
    const tf = [want, S.tf, S.latest.chart_tf, "H4"].find((x) => x && S.candles[x]) || Object.keys(S.candles)[0];
    setTF(tf);
  }

  // Data seçilmiş alətə aiddirmi: başqa alətin faylı (səhv yerləşdirmə, köhnə keş) göstərilməsin.
  function dataProblem(latest, candles) {
    if (!latest || typeof latest !== "object") return "analiz faylı oxunmadı";
    if (INST.symbol && latest.symbol !== INST.symbol) return `analiz ${latest.symbol || "naməlum alət"} üçündür`;
    if (latest.instrument && latest.instrument.key !== PAIR) return `analiz ${latest.instrument.key} üçündür`;
    if (!inRange(latest.price)) return `qiymət ${latest.price} bu alət üçün mümkün aralıqdan kənardadır`;
    const tfs = Object.values(candles || {}).filter((d) => d && Array.isArray(d.c) && d.c.length);
    if (!tfs.length) return "qrafik datası yoxdur";
    if (!tfs.every((d) => inRange(d.c[d.c.length - 1]))) return "qrafikin qiymətləri bu alətin aralığından kənardadır";
    return null;
  }
  // Alət hələ analiz olunmayıb: yalnız "Yeni analiz et" düyməsi işləyir.
  function renderEmpty() {
    const name = INST.symbol || INST.name;
    fill($("status"), `${name}: hələ analiz yoxdur`);
    $("verdict").textContent = "Analiz yoxdur";
    $("verdict").className = "verdict__label is-neutral";
    $("mt-add").hidden = true; // əməliyyatın rəqəmləri cari qiymətlə yoxlanılır: analiz olmadan forma açılmır
    $("price-text").textContent = `${name} üçün hələ analiz aparılmayıb. ` + (MODE() === "offline" ? 'Yuxarıda "Online et", sonra ' : "") +
      `Qrafik bölməsində "Yeni analiz et" düyməsini basın: 2–3 dəqiqə sonra hər şey burada görünəcək.`;
    renderRun();
  }
  async function load(initial) {
    try {
      const latest = await getData("latest.json");
      if (!latest) {
        if (S.latest) throw new Error(`${DATA}latest.json yoxdur`); // əvvəlki analiz göstərilməyə davam edir
        S.noData = true;
        renderEmpty();
        return;
      }
      if (!initial && S.latest && latest.generated_utc === S.latest.generated_utc) { renderStatus(); return; }
      const [candles, hist, backtest] = await Promise.all([
        getData("candles.json"), getData("history.json").catch(() => null),
        getData("backtest.json").catch(() => null),
      ]);
      const bad = dataProblem(latest, candles);
      if (bad) throw Object.assign(new Error(bad), { wrongData: true });
      S.noData = false;
      S.latest = latest; S.candles = candles; S.history = hist || []; S.backtest = backtest;
      setHolidays(latest.holidays);
      $("load-error").hidden = true;
      renderAll();
      startLive();
    } catch (err) {
      const e = $("load-error");
      e.hidden = false;
      e.textContent = err.wrongData
        ? `${INST.symbol || INST.name} datası yoxlamadan keçmədi (${err.message}), ona görə göstərilmir. ` +
          (S.latest ? "Əvvəlki analiz qalır." : "Bir neçə dəqiqə sonra səhifəni yeniləyin.")
        : S.latest
          ? "Yeni data yüklənmədi, əvvəlki analiz göstərilir. Səhifə 5 dəqiqədən sonra yenidən cəhd edəcək."
          : "Analiz datası yüklənmədi. İnternet bağlantısını yoxlayıb səhifəni yeniləyin.";
      if (!S.latest) fill($("status"), "Data yoxdur");
      console.error(err);
    }
  }

  bindPanels();
  bindRun();
  // Alət bilinəndən sonra: əməliyyatlar, eyniləşdirmə və data alətə görədir.
  boot().then(() => {
    bindTrade();
    applyMode(); // əməliyyatlar oxunandan sonra: hansı alət izləmədədir
    bindSync();
    setInterval(() => load(false), REFRESH_MS);
    setInterval(() => { renderStatus(); if (S.latest) renderPrice(); renderRun(); pollWatch(); }, 60 * 1000);
    document.addEventListener("visibilitychange", () => {
      // Telefon arxa fondan qayıdanda şəbəkə bir anlıq hazır olmur: eyniləşdirmə qısa gecikmə ilə gedir.
      if (!document.hidden) { load(false); pollLive(); pollWatch(); syncSoon(); }
    });
    return load(true);
  }).then(refreshRunState);
})();
