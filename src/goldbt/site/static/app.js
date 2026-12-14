/* GoldBT paneli: data/latest.json, candles.json, history.json oxuyur və göstərir. */
(() => {
  "use strict";

  const LC = window.LightweightCharts;
  const C = {
    ledger: "#18264A", rule: "#2A3A63", gold: "#E0B44C", parchment: "#ECE6D6",
    pewter: "#94A0BA", buy: "#4DB89A", sell: "#D9596B", neutral: "#B9BFCC",
    ema20: "#E0B44C", ema50: "#8FA8E8", ema200: "#C49BE0",
  };
  const REFRESH_MS = 5 * 60 * 1000;
  const LIVE_MS = 60 * 1000;
  const INTRADAY = new Set(["M1", "M5", "M15", "M30", "H1", "H4"]);
  const PERIOD_S = { M1: 60, M5: 300, M15: 900, M30: 1800, H1: 3600, H4: 14400 };

  const S = {
    latest: null, candles: null, history: null, journal: null, backtest: null,
    tf: null, chart: null, series: null, lines: [], liveLine: null, lastShown: null, hist: null,
    view: "bot", tvKey: null, panel: null,
    live: null, liveBars: null, liveTimer: null, tradeLines: [],
  };
  // İkinci görünüş: TradingView vidceti (öz alətləri ilə). Botun xətləri öz qrafikimizdədir.
  const TV_SYMBOL = "OANDA:XAUUSD";
  const TV_INTERVAL = { M1: "1", M5: "5", M15: "15", M30: "30", H1: "60", H4: "240", D1: "D", W1: "W", MN: "M" };
  try { const v = localStorage.getItem("goldbt.chart"); if (v === "bot" || v === "tv") S.view = v; } catch { /* yaddaş bağlıdır */ }
  // "Mənim əməliyyatım": istifadəçinin öz giriş/SL/TP-si, yalnız bu brauzerdə saxlanır.
  const TRADE_KEY = "goldbt.trade";
  S.trade = { entry: null, sl: null, tp: null, style: null };
  try {
    const t = JSON.parse(localStorage.getItem(TRADE_KEY) || "null");
    if (t && typeof t === "object") {
      for (const k of ["entry", "sl", "tp"]) if (typeof t[k] === "number" && t[k] > 0) S.trade[k] = t[k];
      if (typeof t.style === "string") S.trade.style = t.style;
    }
    localStorage.removeItem("goldbt.risk"); // köhnə lot hesabının parametrləri
  } catch { /* yaddaş bağlıdır və ya pozulub */ }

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
  const px = (x) => (isNum(x) ? x.toFixed(2) : "—");
  const signed = (x, nd = 0) => (isNum(x) ? (x > 0 ? "+" : x < 0 ? "−" : "") + Math.abs(x).toFixed(nd) : "—");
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

  // ---------- status ----------
  function renderStatus() {
    const L = S.latest;
    if (!L) return;
    const ageMin = (Date.now() - new Date(L.generated_utc).getTime()) / 60000;
    let dot = "dot", text;
    if (!L.market_open) {
      text = ["Bazar bağlıdır. ", "Son analiz ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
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
    const qb = $("quote-bias");
    qb.className = "quote__bias " + tone(L.bias.score);
    fill(qb, L.bias.label, h("small", {}, signed(L.bias.score)));
    $("bias-scale").setAttribute("aria-label", `Ümumi bal ${signed(L.bias.score)} (−100 ilə +100 arası)`);

    const f = L.fundamental;
    const parts = [
      h("div", {}, h("dt", {}, "Ümumi bal"), h("dd", { class: tone(L.bias.score) }, signed(L.bias.score))),
      h("div", {}, h("dt", {}, `Texniki, ${Math.round(L.blend.technical * 100)}% pay`),
        h("dd", {}, signed(L.technical.score), h("small", {}, `uyğunluq ${pct(L.technical.alignment)}`))),
      h("div", {}, h("dt", {}, `Fundamental, ${Math.round(L.blend.fundamental * 100)}% pay`),
        h("dd", {}, isNum(f.score) ? signed(f.score) : "—", h("small", {}, isNum(f.score) ? f.label : "data yoxdur"))),
    ];
    fill($("verdict-parts"), parts);

    const risk = $("event-risk");
    risk.hidden = !f.event_risk;
    risk.textContent = f.event_risk || "";
  }

  // ---------- canlı qiymət ----------
  function liveFresh() {
    const b = S.liveBars;
    return Boolean(b && b.t.length && Date.now() / 1000 - b.t[b.t.length - 1] < 15 * 60);
  }
  const livePrice = () => (liveFresh() ? S.liveBars.c[S.liveBars.c.length - 1] : null);
  const curPrice = () => livePrice() ?? S.latest.price;
  function liveNote() {
    const L = S.latest;
    if (!L.market_open) return "Bazar bağlıdır.";
    const r = S.live && !S.live.ok ? S.live.reason : null;
    if (r === "budget") return "Canlı yenilənmə bu gün üçün dayandırılıb: günlük sorğu limitinin qalanı analizlərə saxlanılır.";
    if (r === "no_key") return "Canlı qiymət qoşulmayıb.";
    if (r || S.live === false) return "Canlı qiymət müvəqqəti alınmadı, dəqiqə sonra yenidən yoxlanacaq.";
    return "";
  }
  function renderPrice() {
    const L = S.latest;
    const live = livePrice();
    $("ingot-price").textContent = px(curPrice());
    $("quote-price").textContent = px(curPrice());
    const at = `${px(L.price)} (${when(L.generated_utc)})`;
    if (live !== null) {
      const t = S.liveBars.t[S.liveBars.t.length - 1] + 60;
      $("price-text").textContent = `Canlı qiymət, ${fmtDate(new Date(t * 1000)).split(", ")[1]} yerli vaxtla. Analiz anında: ${at}.`;
    } else {
      $("price-text").textContent = `Analiz anındakı qiymət: ${at}, yerli vaxtla. ${liveNote()}`.trim();
    }
  }
  function liveR(e, price) {
    const sign = e.direction === "ALIŞ" ? 1 : -1;
    const move = (sign * (price - e.entry)) / e.risk;
    return e.tp1_hit ? 0.5 * ((sign * (e.tp1 - e.entry)) / e.risk) + 0.5 * move : move;
  }
  async function pollLive() {
    if (document.hidden || !S.latest || !S.latest.market_open) return;
    try {
      const r = await fetch("api/live");
      if (!r.ok) throw new Error(`api/live: ${r.status}`);
      S.live = await r.json();
      if (S.live.ok && S.live.bars && S.live.bars.t.length) S.liveBars = S.live.bars;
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
    renderJournal();
  }
  function startLive() {
    if (S.liveTimer) return;
    pollLive();
    S.liveTimer = setInterval(pollLive, LIVE_MS);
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
    const btn = $("run-btn");
    btn.disabled = busy || S.runConfigured === false;
    btn.textContent = R.phase === "running" ? "Analiz gedir…" : R.phase === "sending" ? "Başladılır…" : "Yeni analiz et";
    $("run-code").hidden = R.phase !== "asking";
    let msg = R.msg || "";
    if (R.phase === "running") {
      msg = `Analiz gedir: ${elapsed(Date.now() - R.since)} keçib. Adətən 2–3 dəqiqə çəkir, hazır olanda səhifə özü yenilənəcək.`;
    } else if (!msg && R.phase === "asking") {
      msg = "Analiz kodunu yazın.";
    } else if (!msg && S.runConfigured === false) {
      msg = NOT_CONFIGURED;
    } else if (!msg && L) {
      msg = `Son analiz ${ago(L.generated_utc)} (${when(L.generated_utc)}). Bot özü analiz etmir: yeni qiymətlərlə yeniləmək üçün düyməyə basın.`;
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
  function watchRun(since) {
    stopRunTimers();
    S.run = { phase: "running", since, base: S.latest ? S.latest.generated_utc : null };
    renderRun();
    S.runTimers = [setInterval(renderRun, 1000), setInterval(checkRun, RUN_POLL_MS)];
  }
  async function checkRun() {
    const R = S.run;
    if (R.phase !== "running") return stopRunTimers();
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
          && Date.parse(run.created) >= R.since - 60000) {
        return runNote("Analiz xəta ilə bitdi, sayt yenilənmədi. Bir az sonra yenidən basın; təkrarlansa, GitHub-da Actions bölməsindəki loga baxın.");
      }
    } catch { /* növbəti yoxlamada */ }
    if (S.run === R && Date.now() - R.since > RUN_TIMEOUT_MS) {
      runNote("Analiz gözləniləndən uzun çəkir. Bir neçə dəqiqə sonra səhifəni yeniləyin.");
    }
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
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ code }),
      });
      b = await r.json();
    } catch {
      return runNote("Saytın serveri cavab vermədi. İnterneti yoxlayıb bir az sonra yenidən basın.");
    }
    if (b.ok) {
      setCode(code);
      return watchRun(Date.now());
    }
    if (b.reason === "bad_code") {
      setCode("");
      S.run = { phase: "asking", msg: "Kod yanlışdır. Yenidən yazın.", bad: true };
      renderRun();
      $("run-code-input").select();
      return;
    }
    if (b.reason !== "not_configured") setCode(code); // kod düzdür, səbəb başqadır
    switch (b.reason) {
      case "running":
        return watchRun(Date.parse(b.started) || Date.now());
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
      if (st.ok && st.running && st.run && S.run.phase === "idle") return watchRun(Date.parse(st.run.created) || Date.now());
      if (!st.ok && st.reason === "token" && S.run.phase === "idle") {
        return runNote(tokenMessage(st.gh_status));
      }
    } catch { /* funksiya yoxdur (məs. lokal baxış) */ }
    renderRun();
  }
  function bindRun() {
    $("run-btn").addEventListener("click", () => {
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
      autosize: true, symbol: TV_SYMBOL, interval: TV_INTERVAL[S.tf] || "60", timezone: tvTimezone(),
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
    $("tv-note").hidden = !tv;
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
  const tzShift = (t) => t - new Date(t * 1000).getTimezoneOffset() * 60;
  function chartBase(el, extra = {}) {
    return LC.createChart(el, {
      autoSize: true,
      layout: { background: { type: LC.ColorType.Solid, color: C.ledger }, textColor: C.pewter, fontFamily: "Archivo, sans-serif", fontSize: 12 },
      grid: { vertLines: { color: "rgba(42,58,99,0.45)" }, horzLines: { color: "rgba(42,58,99,0.45)" } },
      rightPriceScale: { borderColor: C.rule },
      timeScale: {
        borderColor: C.rule, rightOffset: 6,
        tickMarkFormatter: (t, type) => {
          const d = new Date(t * 1000);
          if (type === 0) return String(d.getUTCFullYear());
          if (type === 1) return MON[d.getUTCMonth()];
          if (type === 2) return `${d.getUTCDate()} ${MON[d.getUTCMonth()]}`;
          return `${two(d.getUTCHours())}:${two(d.getUTCMinutes())}`;
        },
      },
      crosshair: { mode: LC.CrosshairMode.Normal },
      localization: {
        // Vaxtlar artıq yerli saata sürüşdürülüb, ona görə UTC kimi oxunur.
        timeFormatter: (t) => fmtDate(new Date(t * 1000), true),
      },
      ...extra,
    });
  }
  function ensureChart() {
    if (S.chart) return;
    S.chart = chartBase($("chart"));
    const line = (color, width = 1, style = LC.LineStyle.Solid) => S.chart.addSeries(LC.LineSeries, {
      color, lineWidth: width, lineStyle: style, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false,
      autoscaleInfoProvider: () => null, // miqyas şamlara görə qurulur
    });
    S.series = {
      candles: S.chart.addSeries(LC.CandlestickSeries, {
        upColor: C.buy, downColor: C.sell, wickUpColor: C.buy, wickDownColor: C.sell, borderVisible: false,
        priceLineVisible: false, lastValueVisible: false,
        // Miqyas şamlara görə qurulur, əməliyyatınızın xətləri də ekrana sığsın deyə daxil edilir.
        autoscaleInfoProvider: (orig) => {
          const r = orig();
          const ps = tradePrices();
          if (!r || !r.priceRange || !ps.length) return r;
          return { ...r, priceRange: {
            minValue: Math.min(r.priceRange.minValue, ...ps), maxValue: Math.max(r.priceRange.maxValue, ...ps) } };
        },
      }),
      ema20: line(C.ema20), ema50: line(C.ema50), ema200: line(C.ema200, 2),
      st_up: line(C.buy, 2, LC.LineStyle.Dotted), st_dn: line(C.sell, 2, LC.LineStyle.Dotted),
    };
  }
  // Bazar günü və şənbə dəqiqələri bazar ertəsinin D1 şamına aiddir (serverdəki kimi).
  function dayBucket(t) {
    let d = Math.floor(t / 86400) * 86400;
    const wd = new Date(d * 1000).getUTCDay();
    if (wd === 6) d += 2 * 86400;
    else if (wd === 0) d += 86400;
    return d;
  }
  // Bağlanmış şamlar + analiz anında formalaşan şam + ondan sonrakı canlı 1 dəqiqəlik şamlar (UTC).
  function barsFor(tf) {
    const d = S.candles[tf];
    const bars = d.t.map((t, i) => ({ time: t, open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] }));
    if (d.forming) bars.push({ time: d.forming.t, open: d.forming.o, high: d.forming.h, low: d.forming.l, close: d.forming.c });
    const L = S.liveBars;
    if (!L || !bars.length) return bars;
    const p = PERIOD_S[tf];
    for (let i = 0; i < L.t.length; i++) {
      const mt = L.t[i];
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
    return bars;
  }
  const shown = (b, intraday) => (intraday ? { ...b, time: tzShift(b.time) } : b);
  function liveChart() {
    if (!S.chart || S.view !== "bot" || !S.candles || !S.candles[S.tf]) return;
    const bars = barsFor(S.tf);
    if (!bars.length) return;
    const intraday = INTRADAY.has(S.tf);
    const from = S.lastShown ?? bars[bars.length - 1].time;
    for (const b of bars) if (b.time >= from) S.series.candles.update(shown(b, intraday));
    S.lastShown = bars[bars.length - 1].time;
    if (S.liveLine) S.liveLine.applyOptions({ price: curPrice(), title: livePrice() !== null ? "Canlı" : "Analiz" });
  }
  function renderChart() {
    ensureChart();
    const d = S.candles[S.tf];
    const intraday = INTRADAY.has(S.tf);
    const T = d.t.map((t) => (intraday ? tzShift(t) : t));
    const bars = barsFor(S.tf);
    S.chart.applyOptions({ timeScale: { timeVisible: intraday, secondsVisible: false } });
    S.series.candles.setData(bars.map((b) => shown(b, intraday)));
    S.lastShown = bars.length ? bars[bars.length - 1].time : null;
    for (const k of ["ema20", "ema50", "ema200", "st_up", "st_dn"]) {
      S.series[k].setData(T.map((t, i) => (isNum(d[k][i]) ? { time: t, value: d[k][i] } : { time: t })));
    }
    for (const pl of S.lines) S.series.candles.removePriceLine(pl);
    S.lines = [];
    const add = (price, color, title, style = LC.LineStyle.Dashed, width = 1) => {
      if (isNum(price)) S.lines.push(S.series.candles.createPriceLine({ price, color, title, lineStyle: style, lineWidth: width, axisLabelVisible: true }));
    };
    const t = tfData(S.tf);
    if (t && t.ok) {
      // Qrafikdə hər tərəfdən ən yaxın iki zona; tam siyahı aşağıdadır.
      for (const lv of (t.levels.resistance || []).slice(0, 2)) add(lv.price, "rgba(217,89,107,0.75)", "Müq");
      for (const lv of (t.levels.support || []).slice(0, 2)) add(lv.price, "rgba(77,184,154,0.75)", "Dəst");
    }
    for (const s of S.latest.setups.filter((x) => x.tf === S.tf)) {
      add(s.stop_loss, C.sell, "SL", LC.LineStyle.Solid, 2);
      add(s.tp1, C.buy, "TP1", LC.LineStyle.Solid);
      add(s.tp2, C.buy, "TP2", LC.LineStyle.Solid, 2);
    }
    S.liveLine = S.series.candles.createPriceLine({
      price: curPrice(), color: C.gold, title: livePrice() !== null ? "Canlı" : "Analiz",
      lineStyle: LC.LineStyle.Solid, lineWidth: 2, axisLabelVisible: true,
    });
    S.lines.push(S.liveLine);
    const n = bars.length;
    S.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - 140), to: n + 6 });
    $("chart").setAttribute("aria-label", `XAUUSD ${S.tf} şam qrafiki, son ${n} bar`);

    drawTrade();
  }
  function renderLegend() {
    const hasSetup = S.latest.setups.some((x) => x.tf === S.tf);
    const item = (color, text, dash = false) => h("li", {}, h("i", { class: dash ? "dash" : null, style: dash ? `color:${color}` : `background:${color}` }), text);
    fill($("chart-legend"), [
      item(C.ema20, "EMA 20"), item(C.ema50, "EMA 50"), item(C.ema200, "EMA 200"),
      item(C.buy, "Supertrend", true), item(C.gold, "Canlı qiymət (dəqiqədə bir)"),
      item(C.sell, "Müqavimət", true), item(C.buy, "Dəstək", true),
      hasSetup ? item(C.buy, `${S.tf} ideyası: SL və TP xətləri`) : null,
      S.tradeLines.length ? item(C.parchment, "Mənim əməliyyatım: giriş, SL, TP", true) : null,
    ]);
  }

  // ---------- seçilmiş TF detalları ----------
  function renderDetail() {
    const t = tfData(S.tf);
    const box = $("tf-detail");
    if (!t || !t.ok) { fill(box, h("p", { class: "muted" }, `${S.tf}: analiz üçün kifayət qədər bar yoxdur.`)); return; }
    const m = t.metrics;

    const signals = h("div", {},
      h("h3", {}, `${S.tf} siqnalları: ${t.label} ${signed(t.score)}`),
      h("ul", { class: "signals" }, t.signals.map((s) =>
        h("li", {}, h("span", { class: "sig__name" }, s.name), h("span", { class: "sig__note" }, s.note), mini(s.value)))),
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

    const st = t.structure || {};
    const fib = t.fib;
    const facts = [
      ["Struktur", st.pattern + (st.bos ? `, BOS ${st.bos}` : "")],
      ["Son zirvə / dib", `${px(st.last_high)} / ${px(st.last_low)}`],
      ["EMA 20 / 50", `${px(m.ema20)} / ${px(m.ema50)}`],
      ["EMA 200", px(m.ema200)],
      ["Supertrend", px(m.supertrend)],
      ["ATR", `${px(m.atr)} (${isNum(m.atr_pct) ? m.atr_pct.toFixed(2) : "—"}%)`],
      ["Bollinger eni", isNum(m.bb_width_pctile) ? `son 100 barın ${pct(m.bb_width_pctile)}-i` : "—"],
    ];
    if (fib) {
      facts.push(["Fibonacci", `${fib.direction}, geri çəkilmə ${pct(fib.depth)}`]);
      facts.push(["38.2 / 50 / 61.8", `${px(fib.levels["0.382"])} / ${px(fib.levels["0.500"])} / ${px(fib.levels["0.618"])}`]);
    }
    const context = h("div", {},
      h("h3", {}, "Kontekst"),
      h("dl", { class: "facts" }, facts.map(([k, v]) => [h("dt", {}, k), h("dd", {}, v)])),
      t.warnings.length ? h("ul", { class: "warnings" }, t.warnings.map((w) => h("li", {}, w))) : null);

    fill(box, signals, levels, context);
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
      if (r.avoid_extreme) parts.push("giriş TF-in RSI-ı həddən artıq zonada deyil");
      if (r.cooldown_bars) parts.push(`stopdan sonra ${r.cooldown_bars} ${hz[k] ? hz[k].setup_tf : ""} şamı fasilə`.replace("  ", " "));
      return parts.length ? `${hz[k] ? hz[k].name : k}: ${parts.join("; ")}.` : null;
    }).filter(Boolean);
  }
  function ideasFooter() {
    const L = S.latest;
    const paused = (L.paused || []).map((x) => h("p", {},
      `${x.horizon_name} ${x.direction === "ALIŞ" ? "alış" : "satış"} ideyası fasilədədir: bu istiqamətdə son ideya stopla bağlanıb. Fasilə ${when(x.until)} bitir.`));
    const rules = styleRules(L.setup_rules);
    if (!paused.length && !rules.length) return null;
    return h("div", { class: "ideas__foot" }, paused,
      rules.length ? h("p", { class: "note" }, "Üslubların əlavə qaydaları (keçmiş data yoxlaması ilə seçilib): ", rules.join(" ")) : null);
  }
  // Qrafik bölməsində ideyaların qısa siyahısı: səviyyələr kartlara keçmədən görünür.
  function renderChartIdeas() {
    const L = S.latest;
    const box = $("chart-ideas");
    const toIdeas = (text) => h("button", { type: "button", class: "linkbtn", onclick: () => setPanel("ideyalar") }, text);
    if (!L.setups.length) {
      fill(box, h("p", { class: "chartideas__foot" }, h("span", {}, "Hazırda şərtləri ödəyən ideya yoxdur."), toIdeas("Səbəbi İdeyalar bölməsində")));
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
      h("span", { class: "chartidea__who" }, `${s.horizon_name}, ${s.tf}`),
      h("span", { class: "chartidea__lv", "aria-hidden": "true" },
        lv("Giriş", `${px(s.entry_low)}–${px(s.entry_high)}`), lv("SL", px(s.stop_loss)), lv("TP1", px(s.tp1)), lv("TP2", px(s.tp2))));
    }), h("p", { class: "chartideas__foot" },
      h("span", {}, "Sətrə basın: ideyanın taymfreymi açılır, SL və TP xətləri qrafikdə görünür."),
      toIdeas("Yoxlama siyahısı İdeyalar bölməsində")));
  }
  function renderIdeas() {
    const L = S.latest;
    const n = L.setups.length;
    $("ideas-count").textContent = n || "";
    $("t-ideyalar").setAttribute("aria-label", n ? `İdeyalar, ${n} ideya` : "İdeyalar");
    renderChartIdeas();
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
            h("div", {}, h("dt", {}, "Risk, $/unsiya"), h("dd", {}, `${px(s.risk)}`, h("span", { class: "muted" }, ` 1:${rr}`)))),
          track(s),
          h("p", { class: "idea__live", "data-key": `${s.horizon_key}:${s.direction}` }),
          s.notes.length ? h("ul", { class: "idea__notes" }, s.notes.map((n) => h("li", {}, n))) : null,
          h("div", { class: "idea__help", "data-key": `${s.horizon_key}:${s.direction}` })));
    }), ideasFooter());
    renderIdeasLive();
  }
  // İdeya kartında: qiymətin stop və TP1-ə məsafəsi.
  function renderIdeasLive() {
    if (!S.latest) return;
    const p = curPrice();
    const live = livePrice() !== null;
    for (const el of document.querySelectorAll(".idea__live")) {
      const s = S.latest.setups.find((x) => `${x.horizon_key}:${x.direction}` === el.dataset.key);
      if (!s) continue;
      const long = s.direction === "ALIŞ";
      const toSL = long ? p - s.stop_loss : s.stop_loss - p;
      const toTP = long ? s.tp1 - p : p - s.tp1;
      const parts = [`${live ? "Qiymət indi" : "Analiz anında qiymət"} ${px(p)}: `];
      if (toSL <= 0) parts.push("stop səviyyəsi keçilib.");
      else if (toTP <= 0) parts.push("TP1 səviyyəsi keçilib.");
      else parts.push(`stopa ${px(toSL)}$, TP1-ə ${px(toTP)}$ qalır.`);
      el.textContent = parts.join("");
    }
    for (const el of document.querySelectorAll(".idea__help")) {
      const s = S.latest.setups.find((x) => `${x.horizon_key}:${x.direction}` === el.dataset.key);
      if (s) fill(el, ideaHelp(s, p));
    }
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
        head: `Qiymət zonadan ${px(gap)}$ ${long ? "yuxarı" : "aşağı"} gedib.`,
        text: `İndi girsəniz, eyni stopla risk ${px(risk)}$, TP2-yə qədər 1:${rr.toFixed(1)} olur. ` +
          `Qiymətin arxasınca qaçmayın: zonaya ${long ? "Buy" : "Sell"} Limit ${px(edge)} qoymaq və ya bir az sonra analizi yeniləmək olar.`,
      };
    }
    // Qiymət zonadan stopa tərəf çıxıb: limit order mənasızdır, hesab cari qiymətlədir.
    return {
      key: "against", cls: "is-warn", entry: p,
      head: `Qiymət zonadan stopa tərəf ${px(gap)}$ çıxıb.`,
      text: `Stopa ${px(toSL)}$ qalır. Bu, ideyanın zəiflədiyini göstərə bilər; analizi yeniləyib baxmaq daha ehtiyatlıdır.`,
    };
  }
  // Yaxın 4 saatda və ya son 30 dəqiqədə yüksək təsirli ABŞ xəbəri; təqvim alınmayıbsa undefined.
  function newsNear() {
    const f = S.latest.fundamental;
    if ((f.errors || []).some((e) => e.includes("təqvim"))) return undefined;
    const now = Date.now();
    return [...(f.recent || []), ...(f.upcoming || [])]
      .map((e) => ({ ...e, ms: new Date(e.time).getTime() }))
      .filter((e) => e.ms >= now - NEWS_AFTER_MIN * 60000 && e.ms <= now + NEWS_AHEAD_H * 3600000)
      .sort((a, b) => a.ms - b.ms)[0] || null;
  }
  function checklist(s, st) {
    const items = [];
    items.push({ ok: st.key === "in", text: st.key === "in" ? "Qiymət giriş zonasındadır" : "Qiymət giriş zonasında deyil" });
    items.push(typeof s.tf_confirms === "boolean"
      ? { ok: s.tf_confirms, text: `Giriş taymfreymi (${s.tf}) ${s.tf_confirms ? "təsdiqləyir" : "hələ təsdiqləmir"}` }
      : { ok: null, text: "Giriş taymfreyminin təsdiqi bilinmir" });
    if (!isNum(S.latest.fundamental.score)) items.push({ ok: null, text: "Fundamental data yoxdur" });
    else if (s.fund_agrees === false) items.push({ ok: false, text: "Fundamental fon əks istiqamətdədir" });
    else items.push({ ok: true, text: s.fund_agrees ? "Fundamental fon ideyanı dəstəkləyir" : "Fundamental fon neytraldır, əks deyil" });
    const ev = newsNear();
    if (ev === undefined) items.push({ ok: null, text: "Xəbər təqvimi alınmayıb" });
    else if (ev) items.push({ ok: false, text: `Yüksək təsirli xəbər: ${ev.title}, ${ev.ms > Date.now() ? inHours(ev.time) : "indicə çıxıb"}` });
    else items.push({ ok: true, text: `Yaxın ${NEWS_AHEAD_H} saatda yüksək təsirli ABŞ xəbəri yoxdur` });
    const sim = S.backtest && S.backtest.simulation ? S.backtest.simulation.find((m) => m.key === s.horizon_key) : null;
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
    const keep = h("p", { class: "idea__keep" }, "Kart hər yeni analizlə dəyişir. Əməliyyat açsanız, səviyyələrini Qrafik bölməsindəki ",
      h("button", { type: "button", class: "linkbtn", onclick: openTradeForm }, "\"Mənim əməliyyatım\""), " formuna yazın.");
    const head = h("p", { class: "idea__entry " + st.cls }, h("strong", {}, st.head), st.text ? " " + st.text : null);
    if (st.key === "stop" || st.key === "tp1") return [head, keep];
    const items = checklist(s, st);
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
  // ---------- mənim əməliyyatım: istifadəçinin giriş/SL/TP-si ----------
  const TRADE_FIELDS = { entry: "mt-entry", sl: "mt-sl", tp: "mt-tp" };
  const TRADE_NAME = { entry: "Giriş", sl: "Stop Loss", tp: "Take Profit" };
  const TRADE_BAND = 0.2; // cari qiymətdən ±20%-dən uzaq rəqəm yəqin ki, yazı səhvidir
  const plausible = (v) => isNum(v) && v > 0 && (!S.latest || Math.abs(v - curPrice()) <= curPrice() * TRADE_BAND);
  // Qrafikdə göstəriləcək (və miqyasa daxil ediləcək) qiymətlər.
  const tradePrices = () => Object.keys(TRADE_FIELDS).map((k) => S.trade[k]).filter(plausible);
  function tradeCalc() {
    const T = S.trade;
    const filled = Object.keys(TRADE_FIELDS).filter((k) => isNum(T[k]));
    if (!filled.length) return { empty: true };
    const far = filled.find((k) => !plausible(T[k]));
    if (far) return { far, error: `${TRADE_NAME[far]} cari qiymətdən (${px(curPrice())}) çox uzaqdır: rəqəmi yoxlayın.` };
    if (filled.length < 3) return { hint: "Giriş, Stop Loss və Take Profit-in üçünü də yazın: zərər/mənfəət nisbəti onda hesablanacaq." };
    if (T.sl === T.entry) return { error: "Stop Loss girişlə eyni ola bilməz." };
    const long = T.sl < T.entry;
    if (long ? T.tp <= T.entry : T.tp >= T.entry) {
      return { error: long
        ? "SL girişdən aşağıdadır, yəni alışdır: Take Profit girişdən yuxarıda olmalıdır."
        : "SL girişdən yuxarıdadır, yəni satışdır: Take Profit girişdən aşağıda olmalıdır." };
    }
    const sign = long ? 1 : -1;
    const risk = Math.abs(T.entry - T.sl);
    const reward = Math.abs(T.tp - T.entry);
    const p = curPrice();
    return { long, sign, risk, reward, ratio: reward / risk, p, move: sign * (p - T.entry), toSL: sign * (p - T.sl), toTP: sign * (T.tp - p) };
  }
  function drawTrade() {
    if (!S.series) return;
    for (const pl of S.tradeLines) S.series.candles.removePriceLine(pl);
    S.tradeLines = [];
    const T = S.trade;
    const add = (price, color, title) => {
      if (plausible(price)) {
        S.tradeLines.push(S.series.candles.createPriceLine({
          price, color, title, lineStyle: LC.LineStyle.LargeDashed, lineWidth: 2, axisLabelVisible: true,
        }));
      }
    };
    add(T.entry, C.parchment, "Girişim");
    add(T.sl, C.sell, "Mənim SL");
    add(T.tp, C.buy, "Mənim TP");
    renderLegend();
  }
  // Zərər ← giriş → mənfəət şkalası: solda SL, sağda TP, qızılı nöqtə cari qiymət.
  function tradeBar(c) {
    const whole = c.risk + c.reward;
    const at = (x) => `${Math.min(100, Math.max(0, (x / whole) * 100)).toFixed(1)}%`;
    const entryAt = at(c.risk);
    return h("div", { class: "mtbar", "aria-hidden": "true" },
      h("div", { class: "mtbar__track" },
        h("span", { class: "mtbar__loss", style: `width:${entryAt}` }),
        h("span", { class: "mtbar__gain", style: `left:${entryAt}` }),
        h("span", { class: "mtbar__entry", style: `left:${entryAt}` }),
        h("span", { class: "mtbar__now", style: `left:${at(c.toSL)}` })),
      h("div", { class: "mtbar__labels" },
        h("span", {}, `SL ${px(S.trade.sl)}`), h("span", {}, `TP ${px(S.trade.tp)}`)));
  }
  // ---------- əməliyyat izləyicisi: son analiz əməliyyatın planını pozurmu ----------
  // Qərar üslubun giriş TF-inin bağlanmış şamlarına görədir; daha kiçik TF-lərin dönməsi səs-küydür.
  const TF_ORDER = ["M1", "M5", "M15", "M30", "H1", "H4", "D1", "W1", "MN"];
  const TF_HOURS = { M15: 0.25, M30: 0.5, H1: 1, H4: 4, D1: 24, W1: 168 };
  const CADENCE = { M15: "15 dəqiqədən bir", H1: "saatda bir", H4: "4 saatda bir", D1: "gündə bir" };
  const tfOf = (name) => (S.latest.timeframes || []).find((t) => t.tf === name && t.ok) || null;
  function tradeStyles() { return (S.latest.horizons || []).filter((x) => x && x.key && x.setup_tf); }
  function tradeStyle(long) {
    const all = tradeStyles();
    const saved = all.find((x) => x.key === S.trade.style);
    if (saved) return saved;
    // Seçilməyibsə: əməliyyat istiqamətində ideya olan ilk üslub, yoxdursa Intraday.
    const idea = (S.latest.setups || []).find((x) => (x.direction === "ALIŞ") === long);
    return all.find((x) => idea && x.key === idea.horizon_key) || all.find((x) => x.key === "intraday") || all[0] || null;
  }
  function tradeWatch(c) {
    const L = S.latest;
    const hz = tradeStyle(c.long);
    if (!hz) return null;
    const s = c.long ? 1 : -1;
    const dir = c.long ? "alış" : "satış";
    const tf = hz.setup_tf;
    const bad = [], warn = [], good = [];
    if (c.toSL <= 0) bad.push("Qiymət stop səviyyənizi keçib.");
    else if (c.toSL < 0.3 * c.risk) warn.push(`Qiymət stopa yaxındır: ${px(c.toSL)}$ qalır.`);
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
    const stale = L.market_open && TF_HOURS[tf] && ageH > TF_HOURS[tf];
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
  function renderStyle() {
    const sel = $("mt-style");
    const all = tradeStyles();
    const c = tradeCalc();
    const cur = tradeStyle(c.long !== undefined ? c.long : true);
    if (sel.options.length !== all.length) {
      fill(sel, all.map((x) => h("option", { value: x.key }, `${x.name} (${x.setup_tf})`)));
    }
    if (cur) sel.value = cur.key;
  }
  function renderTrade() {
    const out = $("mt-out");
    const T = S.trade;
    $("mt-clear").hidden = !Object.keys(TRADE_FIELDS).some((k) => isNum(T[k]));
    if (S.latest) renderStyle();
    if (!S.latest) return;
    const c = tradeCalc();
    if (c.empty) {
      fill(out, h("p", { class: "muted" }, "Brokerdə açdığınız əməliyyatın giriş, SL və TP-sini yazın: xətlər qrafikdə görünəcək və zərər/mənfəət nisbəti hesablanacaq."));
      return;
    }
    if (c.hint) { fill(out, h("p", { class: "muted" }, c.hint)); return; }
    // Rəqəm hələ yazılırsa (məs. "369"), xəta yerinə gözləyirik; xanadan çıxanda xəta göstərilir.
    if (c.far && document.activeElement === $(TRADE_FIELDS[c.far])) { fill(out, h("p", { class: "muted" }, "Rəqəmi tam yazın.")); return; }
    if (c.error) { fill(out, h("p", { class: "mytrade__error" }, c.error)); return; }
    const R = c.move / c.risk;
    const live = livePrice() !== null;
    let state;
    if (c.toSL <= 0) state = "stop səviyyəsi keçilib.";
    else if (c.toTP <= 0) state = "TP səviyyəsi keçilib.";
    else state = `stopa ${px(c.toSL)}$, TP-yə ${px(c.toTP)}$ qalır.`;
    const cls = c.move > 0 ? "is-buy" : c.move < 0 ? "is-sell" : null;
    fill(out,
      h("dl", { class: "mytrade__nums" },
        h("div", {}, h("dt", {}, "İstiqamət"), h("dd", { class: c.long ? "is-buy" : "is-sell" }, c.long ? "Alış" : "Satış")),
        h("div", {}, h("dt", {}, "Mümkün zərər"), h("dd", { class: "is-sell" }, `${px(c.risk)}$`)),
        h("div", {}, h("dt", {}, "Mümkün mənfəət"), h("dd", { class: "is-buy" }, `${px(c.reward)}$`)),
        h("div", { class: "mytrade__ratio" }, h("dt", {}, "Zərər / mənfəət"), h("dd", {}, `1 : ${c.ratio.toFixed(2)}`)),
        h("div", {}, h("dt", {}, "Hazırkı nəticə"), h("dd", { class: cls }, `${signed(c.move, 2)}$`, h("small", {}, ` ${signed(R, 2)}R`)))),
      tradeBar(c),
      h("p", { class: "mytrade__live" }, `${live ? "Qiymət indi" : "Analiz anında qiymət"} ${px(c.p)}: ${state}`),
      h("p", { class: "note" }, "Məbləğlər 1 unsiya üçündür. R: hazırkı nəticənin mümkün zərərə nisbəti (+1R qazanc riskə bərabərdir, −1R stopdur)."),
      c.toTP > 0 ? (() => { const w = tradeWatch(c); return w ? watchBlock(w) : null; })() : null);
  }
  function bindTrade() {
    const save = () => { try { localStorage.setItem(TRADE_KEY, JSON.stringify(S.trade)); } catch { /* yaddaş bağlıdır */ } };
    const update = () => { save(); drawTrade(); renderTrade(); };
    for (const [k, id] of Object.entries(TRADE_FIELDS)) {
      const el = $(id);
      el.value = isNum(S.trade[k]) ? String(S.trade[k]) : "";
      el.addEventListener("input", () => {
        const v = parseFloat(el.value);
        S.trade[k] = v > 0 ? v : null;
        update();
      });
      el.addEventListener("blur", renderTrade);
    }
    $("mt-style").addEventListener("change", (e) => { S.trade.style = e.target.value; update(); });
    $("mt-clear").addEventListener("click", () => {
      S.trade = { entry: null, sl: null, tp: null, style: null };
      for (const id of Object.values(TRADE_FIELDS)) $(id).value = "";
      update();
      $("mt-entry").focus();
    });
    $("mytrade").addEventListener("submit", (e) => e.preventDefault());
    renderTrade();
  }

  // ---------- jurnal ----------
  const OUTCOME = { tp2: "TP2", be: "TP1, sonra giriş", sl: "Stop", expired: "Vaxt bitdi" };
  const r2 = (x) => (isNum(x) ? `${signed(x, 2)}R` : "—");
  function statBox(label, value, cls, small) {
    return h("div", {}, h("dt", {}, label), h("dd", { class: cls || null }, value, small ? h("small", {}, small) : null));
  }
  function renderJournal() {
    const box = $("journal");
    const J = S.journal;
    if (!J || !J.entries || !J.entries.length) {
      fill(box, h("div", { class: "empty" },
        h("p", {}, "Jurnal yenicə başlayıb."),
        h("p", {}, "Bot ideya verən kimi burada qeyd olunacaq. Nəticə ideya TP1, TP2 və ya stopa çatanda yazılır.")));
      return;
    }
    const all = J.stats.all;
    const p = curPrice();
    const summary = all.closed
      ? h("dl", { class: "stats" },
        statBox("Bağlanmış ideya", String(all.closed), null, all.open ? `açıq ${all.open}` : null),
        statBox("TP1-ə stopdan əvvəl çatan", pct(all.win_rate), null, `${all.wins} / ${all.closed}`),
        statBox("Orta nəticə", r2(all.avg_r), tone(all.avg_r, 0.01)),
        statBox("Cəmi", r2(all.total_r), tone(all.total_r, 0.01)))
      : h("p", { class: "muted" }, `Hələ bağlanmış ideya yoxdur. Açıq ideya: ${all.open}.`);

    const groups = J.stats.by_horizon.filter((g) => g.closed || g.open);
    const byHorizon = all.closed ? h("div", { class: "datatable-wrap" }, h("table", { class: "datatable" },
      h("caption", { class: "sr-only" }, "Üslub üzrə nəticələr"),
      h("thead", {}, h("tr", {}, ["Üslub", "Bağlanıb", "Açıq", "TP1 payı", "Orta", "Cəmi"].map((x) => h("th", { scope: "col" }, x)))),
      h("tbody", {}, groups.map((g) => h("tr", {},
        h("td", {}, g.name), h("td", {}, g.closed), h("td", {}, g.open), h("td", {}, pct(g.win_rate)),
        h("td", { class: tone(g.avg_r, 0.01) }, r2(g.avg_r)), h("td", { class: tone(g.total_r, 0.01) }, r2(g.total_r))))))) : null;

    const recent = [...J.entries].reverse().slice(0, 12);
    const rows = recent.map((e) => {
      const long = e.direction === "ALIŞ";
      let state, result;
      if (e.status === "closed") {
        state = `${OUTCOME[e.outcome] || e.outcome}, ${when(e.closed_at)}`;
        result = h("td", { class: tone(e.result_r, 0.01) }, r2(e.result_r));
      } else {
        state = e.status === "tp1" ? "TP1 alınıb, açıq" : "Açıq";
        result = h("td", { class: "muted" }, `indi ${r2(liveR(e, p))}`);
      }
      return h("tr", {},
        h("td", {}, when(e.opened)), h("td", { class: "l" }, e.horizon_name),
        h("td", { class: "l " + (long ? "is-buy" : "is-sell") }, long ? "Alış" : "Satış"),
        h("td", {}, px(e.entry)), h("td", {}, px(e.sl)), h("td", {}, px(e.tp1)), h("td", {}, px(e.tp2)),
        h("td", { class: "l" }, state), result);
    });
    const table = h("div", { class: "datatable-wrap" }, h("table", { class: "datatable" },
      h("thead", {}, h("tr", {}, ["Açılıb", "Üslub", "İstiqamət", "Giriş", "Stop", "TP1", "TP2", "Vəziyyət", "Nəticə"]
        .map((x, i) => h("th", { scope: "col", class: [1, 2, 7].includes(i) ? "l" : null }, x)))),
      h("tbody", {}, rows)));
    fill(box, summary, byHorizon, h("h3", {}, "Son ideyalar"), table);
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
      h("span", { class: "muted" }, isNum(f.score) ? f.label : "Bu keçiddə fundamental data yoxdur"));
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
        h("span", { class: "when" }, when(e.time)), e.title,
        h("span", { class: "vals" }, [soon, ...vals].filter(Boolean).join(", ") || (e.past ? "keçib" : "")));
    }) : h("li", { class: "muted" }, "Son 24 və növbəti 48 saatda ABŞ üzrə yüksək təsirli xəbər yoxdur."));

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
  function renderCommentary() {
    const c = S.latest.commentary;
    const box = $("commentary");
    if (!c || !c.text) {
      fill(box, h("p", { class: "muted" }, "Şərh hələ yoxdur. Claude şərhi gündə dörd dəfə yenilənir."));
      return;
    }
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
        price: chart.addSeries(LC.LineSeries, { priceScaleId: "left", color: C.gold, lineWidth: 1, priceLineVisible: false }),
      };
    }
    const tt = (iso) => tzShift(Math.floor(new Date(iso).getTime() / 1000));
    S.hist.bias.setData(pts.map((p) => ({ time: tt(p.t), value: p.bias })));
    S.hist.price.setData(pts.filter((p) => isNum(p.price)).map((p) => ({ time: tt(p.t), value: p.price })));
    S.hist.chart.timeScale().fitContent();
  }

  // ---------- bölmələr: yuxarıdakı tablar ----------
  const PANELS = ["umumi", "qrafik", "ideyalar", "jurnal", "fundamental", "yoxlama"];
  const TAB_KEY = "goldbt.tab";
  function initialPanel() {
    const hash = location.hash.slice(1);
    if (PANELS.includes(hash)) return hash;
    try { const v = localStorage.getItem(TAB_KEY); if (PANELS.includes(v)) return v; } catch { /* yaddaş bağlıdır */ }
    return "umumi";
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
    try { localStorage.setItem(TAB_KEY, name); } catch { /* yaddaş bağlıdır */ }
    const url = new URL(location.href);
    url.hash = name;
    history.replaceState(null, "", url);
    // Aşağıda olanda yeni bölmə başdan, tab zolağının altından görünsün.
    const top = $("top").offsetTop + $("top").offsetHeight;
    if (!init && changed && scrollY > top) scrollTo({ top, behavior: "auto" });
    // Mobildə aktiv tab zolaqda görünən yerə sürüşsün (səhifə yerində qalır).
    const list = $("sec-tabs");
    const lr = list.getBoundingClientRect();
    const tr = $("t-" + name).getBoundingClientRect();
    if (tr.left < lr.left) list.scrollLeft -= lr.left - tr.left + 16;
    else if (tr.right > lr.right) list.scrollLeft += tr.right - lr.right + 16;
    if (!changed) return;
    // Gizli bölmədə qurulmuş qrafiklər görünəndə ölçü alır: son barlara yenidən fokuslanırıq.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (!S.latest) return;
      if (name === "qrafik" && S.view === "bot" && S.chart) renderChart();
      if (name === "umumi" && S.hist) S.hist.chart.timeScale().fitContent();
    }));
  }
  function openTradeForm() {
    setPanel("qrafik");
    requestAnimationFrame(() => {
      $("mytrade").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
      $("mt-entry").focus({ preventScroll: true });
    });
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
    addEventListener("hashchange", () => { const n = location.hash.slice(1); if (PANELS.includes(n)) setPanel(n); });
    setPanel(initialPanel(), { init: true });
  }

  // ---------- yükləmə ----------
  function renderAll() {
    renderStatus();
    renderHero();
    renderHorizons();
    renderIdeas();
    renderMacro();
    renderPivots();
    renderCommentary();
    renderHistory();
    renderJournal();
    renderBacktest();
    renderRun();
    renderTrade();
    const want = new URL(location.href).searchParams.get("tf");
    const tf = [want, S.tf, S.latest.chart_tf, "H4"].find((x) => x && S.candles[x]) || Object.keys(S.candles)[0];
    setTF(tf);
  }

  async function load(initial) {
    try {
      const latest = await getJSON("data/latest.json");
      if (!initial && S.latest && latest.generated_utc === S.latest.generated_utc) { renderStatus(); return; }
      const [candles, hist, journal, backtest] = await Promise.all([
        getJSON("data/candles.json"), getJSON("data/history.json").catch(() => []),
        getJSON("data/journal.json").catch(() => null), getJSON("data/backtest.json").catch(() => null),
      ]);
      S.latest = latest; S.candles = candles; S.history = hist; S.journal = journal; S.backtest = backtest;
      $("load-error").hidden = true;
      renderAll();
      startLive();
    } catch (err) {
      const e = $("load-error");
      e.hidden = false;
      e.textContent = S.latest
        ? "Yeni data yüklənmədi, əvvəlki analiz göstərilir. Səhifə 5 dəqiqədən sonra yenidən cəhd edəcək."
        : "Analiz datası yüklənmədi. İnternet bağlantısını yoxlayıb səhifəni yeniləyin.";
      if (!S.latest) fill($("status"), "Data yoxdur");
      console.error(err);
    }
  }

  bindPanels();
  bindTrade();
  bindRun();
  load(true).then(refreshRunState);
  setInterval(() => load(false), REFRESH_MS);
  setInterval(() => { renderStatus(); renderRun(); }, 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) { load(false); pollLive(); } });
})();
