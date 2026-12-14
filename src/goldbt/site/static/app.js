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
  const INTRADAY = new Set(["M1", "M5", "M15", "M30", "H1", "H4"]);

  const S = { latest: null, candles: null, history: null, tf: null, chart: null, series: null, lines: [], hist: null, view: "live", tvKey: null };
  // Canlı qrafik: TradingView vidceti (pulsuz, real vaxt). Analiz xətləri isə öz qrafikimizdədir.
  const TV_SYMBOL = "OANDA:XAUUSD";
  const TV_INTERVAL = { M1: "1", M5: "5", M15: "15", M30: "30", H1: "60", H4: "240", D1: "D", W1: "W", MN: "M" };
  try { const v = localStorage.getItem("goldbt.view"); if (v === "live" || v === "analysis") S.view = v; } catch { /* yaddaş bağlıdır */ }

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
    } else if (ageMin > 80) {
      dot = "dot dot--late";
      text = ["Məlumat gecikir. ", "Son analiz ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    } else {
      dot = "dot dot--open";
      text = ["Bazar açıqdır. ", "Yeniləndi ", h("b", {}, ago(L.generated_utc)), ` (${when(L.generated_utc)})`];
    }
    fill($("status"), h("span", { class: dot, "aria-hidden": "true" }), text);
  }

  // ---------- hero ----------
  function renderHero() {
    const L = S.latest;
    $("ingot-price").textContent = px(L.price);
    $("price-text").textContent = `Analiz anındakı qiymət: ${px(L.price)} (${when(L.generated_utc)}, yerli vaxt). Canlı qiymət qrafikdədir.`;
    const v = $("verdict");
    v.textContent = L.bias.label;
    v.className = "verdict__label " + tone(L.bias.score);
    fill($("bias-scale"), scaleBar(L.bias.score, { lg: true, labels: true }));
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
    if (scroll) $("h-chart").scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth", block: "start" });
  }

  function setView(view) {
    S.view = view;
    try { localStorage.setItem("goldbt.view", view); } catch { /* yaddaş bağlıdır */ }
    renderView();
    // Gizli ikən qurulmuş qrafik görünəndə ölçüsünü alır; son barlara yenidən fokuslanırıq.
    if (view === "analysis") requestAnimationFrame(renderChart);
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
    const live = S.view === "live";
    fill($("view-tabs"), [["live", "Canlı"], ["analysis", "Analiz xətləri"]].map(([v, label]) =>
      h("button", { type: "button", class: "tab", "aria-pressed": String(S.view === v), onclick: () => setView(v) }, label)));
    $("tv").hidden = !live;
    $("chart").hidden = live;
    $("chart-legend").hidden = live;
    $("tv-note").hidden = !live;
    if (live) renderLive();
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
      }),
      ema20: line(C.ema20), ema50: line(C.ema50), ema200: line(C.ema200, 2),
      st_up: line(C.buy, 2, LC.LineStyle.Dotted), st_dn: line(C.sell, 2, LC.LineStyle.Dotted),
    };
  }
  function renderChart() {
    ensureChart();
    const d = S.candles[S.tf];
    const intraday = INTRADAY.has(S.tf);
    const T = d.t.map((t) => (intraday ? tzShift(t) : t));
    S.chart.applyOptions({ timeScale: { timeVisible: intraday, secondsVisible: false } });
    S.series.candles.setData(T.map((t, i) => ({ time: t, open: d.o[i], high: d.h[i], low: d.l[i], close: d.c[i] })));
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
    add(S.latest.price, C.gold, "Canlı", LC.LineStyle.Solid, 2);
    const n = d.t.length;
    S.chart.timeScale().setVisibleLogicalRange({ from: Math.max(0, n - 140), to: n + 6 });
    $("chart").setAttribute("aria-label", `XAUUSD ${S.tf} şam qrafiki, son ${n} bar`);

    const hasSetup = S.latest.setups.some((x) => x.tf === S.tf);
    const item = (color, text, dash = false) => h("li", {}, h("i", { class: dash ? "dash" : null, style: dash ? `color:${color}` : `background:${color}` }), text);
    fill($("chart-legend"), [
      item(C.ema20, "EMA 20"), item(C.ema50, "EMA 50"), item(C.ema200, "EMA 200"),
      item(C.buy, "Supertrend", true), item(C.gold, "Canlı qiymət"),
      item(C.sell, "Müqavimət", true), item(C.buy, "Dəstək", true),
      hasSetup ? item(C.buy, `${S.tf} ideyası: SL və TP xətləri`) : null,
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
  function renderIdeas() {
    const L = S.latest;
    if (!L.setups.length) {
      const best = [...L.horizons].sort((a, b) => Math.abs(b.score) - Math.abs(a.score))[0];
      const r = L.setup_rules;
      fill($("ideas"), h("div", { class: "empty" },
        h("p", {}, "Hazırda şərtləri ödəyən ideya yoxdur."),
        h("p", {}, `İdeya üçün üslub qrupunun balı ən azı ±${r.min_score}, uyğunluğu ${pct(r.min_alignment)} olmalıdır. ` +
          (best ? `Ən yaxın: ${best.name}, bal ${signed(best.score)}, uyğunluq ${pct(best.alignment)}.` : ""))));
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
          s.notes.length ? h("ul", { class: "idea__notes" }, s.notes.map((n) => h("li", {}, n))) : null));
    }));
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
      fill(el, h("p", { class: "muted", style: "padding:1.5rem" }, "Tarixçə hər saat yığılır. Bir neçə saatdan sonra burada xətt görünəcək."));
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
    const want = new URL(location.href).searchParams.get("tf");
    const tf = [want, S.tf, S.latest.chart_tf, "H4"].find((x) => x && S.candles[x]) || Object.keys(S.candles)[0];
    setTF(tf);
  }

  async function load(initial) {
    try {
      const latest = await getJSON("data/latest.json");
      if (!initial && S.latest && latest.generated_utc === S.latest.generated_utc) { renderStatus(); return; }
      const [candles, hist] = await Promise.all([getJSON("data/candles.json"), getJSON("data/history.json").catch(() => [])]);
      S.latest = latest; S.candles = candles; S.history = hist;
      $("load-error").hidden = true;
      renderAll();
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

  load(true);
  setInterval(() => load(false), REFRESH_MS);
  setInterval(renderStatus, 60 * 1000);
  document.addEventListener("visibilitychange", () => { if (!document.hidden) load(false); });
})();
