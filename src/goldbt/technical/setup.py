"""Ticarət ideyaları: giriş zonası, SL, TP və etibarlılıq (avtomatik icra yoxdur)."""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

from goldbt.config import Config
from goldbt.instrument import fmt, px
from goldbt.technical.mtf import MTFResult
from goldbt.technical.scoring import TFAnalysis


@dataclass
class Setup:
    horizon_key: str
    horizon_name: str
    tf: str
    direction: str            # "ALIŞ" / "SATIŞ"
    entry_low: float
    entry_high: float
    stop_loss: float
    tp1: float
    tp2: float
    risk: float
    confidence: str
    confidence_value: float
    notes: list[str] = field(default_factory=list)
    # Saytdakı yoxlama siyahısı üçün: giriş TF-i ideya istiqamətini təsdiqləyirmi;
    # fundamental fon uyğundurmu (None: data yoxdur və ya fon neytraldır).
    tf_confirms: bool = True
    fund_agrees: bool | None = None
    # Stopdan sonrakı fasilə (cooldown_mode: warn): ideya göstərilir, fasilənin bitdiyi an burada olur.
    paused_until: object | None = None
    # İdeya istiqamətindəki ən yaxın qarşı səviyyə (satışda dəstək, alışda müqavimət) və ona məsafə, ATR ilə.
    opposite: float | None = None
    room_atr: float | None = None

    @property
    def is_long(self) -> bool:
        return self.direction == "ALIŞ"


@dataclass
class Wait:
    """Gözləmə: istiqamət var, amma qiymət qarşı səviyyənin yanındadır (satışda dəstəyin, alışda müqavimətin).
    Bu ideya deyil: giriş, stop və hədəf verilmir, jurnala düşmür. Hansı halda ideya mümkün olacağını deyir."""
    horizon_key: str
    horizon_name: str
    tf: str
    direction: str            # "ALIŞ" / "SATIŞ"
    level: float              # yaxındakı qarşı səviyyə
    level_tf: str             # həmin səviyyənin taymfreymi (room_tf olanda böyük TF də ola bilər)
    touches: int
    gap: float                # qiymətdən həmin səviyyəyə məsafə (0: səviyyə hələ bağlanışla qırılmayıb)
    min_gap: float            # tələb olunan məsafə (min_room_atr × ATR)
    # Geri çəkilmə zonası: qiymət free_from ilə zone arasına qayıtsa, qarşı səviyyəyə kifayət qədər yer olur.
    # zone öz tərəfindəki səviyyədir (satışda müqavimət, alışda dəstək). None: yaxın səviyyələr arasında yer azdır.
    free_from: float | None
    zone: float | None
    break_level: float        # giriş TF-in şamı bunun o tərəfində bağlansa, yol açılır
    confidence: str
    confidence_value: float

    @property
    def is_long(self) -> bool:
        return self.direction == "ALIŞ"


def _confidence(score: float, alignment: float, fund_score: float | None, long: bool,
                fund_weight: float = 1.0) -> tuple[str, float]:
    """fund_weight: fundamental datanın tamlığı (0..1). Yarımçıq data razılığın/ziddiyyətin təsirini azaldır."""
    if fund_score is None or abs(fund_score) < 15:
        fund = 0.5
    else:
        fund = 0.5 + ((1.0 if (fund_score > 0) == long else 0.0) - 0.5) * fund_weight
    value = 0.5 * min(1.0, abs(score) / 70) + 0.3 * alignment + 0.2 * fund
    label = "Yüksək" if value >= 0.7 else "Orta" if value >= 0.5 else "Aşağı"
    return label, round(value, 2)


def horizon_params(cfg: Config, key: str) -> dict:
    """Ümumi ideya qaydaları + üslubun öz qaydaları (config.yaml: setup.by_horizon)."""
    own = (cfg.setup.get("by_horizon") or {}).get(key) or {}
    return {**{k: v for k, v in cfg.setup.items() if k != "by_horizon"}, **own}


def is_quiet(tfa: TFAnalysis, p: dict) -> bool:
    """min_atr_rank: giriş TF-in ATR dərəcəsi bu həddən yuxarı olmalıdır (dərəcə bilinmirsə filtr yoxdur)."""
    lim, rank = p.get("min_atr_rank"), tfa.metrics.get("atr_rank")
    return lim is not None and rank is not None and rank <= lim


def cooldown_blocks(cfg: Config) -> bool:
    """Fasilə ideyanı gizlədirmi (block), yoxsa yalnız xəbərdarlıqdır (warn)."""
    return str(cfg.setup.get("cooldown_mode", "block")).lower() == "block"


def cooldowns(cfg: Config) -> dict:
    """Üslub -> stopdan sonrakı fasilə (pd.Timedelta): cooldown_bars × giriş TF-in müddəti."""
    from goldbt.data.candles import TF_PERIOD

    out = {}
    for h in cfg.horizons:
        bars = horizon_params(cfg, h.key).get("cooldown_bars") or 0
        if bars and h.setup_tf in TF_PERIOD:
            out[h.key] = TF_PERIOD[h.setup_tf] * int(bars)
    return out


def trend_agrees(results: dict[str, TFAnalysis], p: dict, long: bool) -> bool | None:
    """Böyük TF trendi ideya istiqamətinə uyğundurmu. None: filtr yoxdur və ya data yoxdur.

    trend_mode:
      score       — trend TF-in balı ideya istiqamətində və ən azı trend_min (15);
      not_against — trend TF-in balı əks istiqamətdə trend_min-dən güclü deyil;
      ema         — trend TF-in son bağlanışı EMA50-nin ideya tərəfindədir.
    """
    tf = p.get("trend_tf")
    if not tf:
        return None
    r = results.get(tf)
    if r is None or not r.ok:
        return None
    sign = 1 if long else -1
    mode = p.get("trend_mode", "score")
    lim = float(p.get("trend_min", 15))
    if mode == "not_against":
        return sign * r.score > -lim
    if mode == "ema":
        ema = r.metrics.get("ema50")
        if ema is None or not np.isfinite(ema):
            return None
        return sign * (r.close - ema) > 0
    return sign * r.score >= lim


def level_pool(tfa: TFAnalysis, higher: TFAnalysis | None = None) -> list[tuple[float, int, str]]:
    """Bütün dəstək və müqavimətlər (qiymət, toxunuş, TF). higher: böyük TF-in səviyyələri də sayılır (room_tf)."""
    return [(float(lv["price"]), int(lv["touches"]), r.tf)
            for r in (tfa, higher) if r is not None and r.ok
            for side in ("support", "resistance") for lv in r.levels.get(side, [])]


def opposite_levels(tfa: TFAnalysis, price: float, long: bool, higher: TFAnalysis | None = None) -> list[tuple[float, int, str]]:
    """Qarşı səviyyələr, yaxından uzağa: satışda aşağıdakı dəstəklər, alışda yuxarıdakı müqavimətlər.
    Səviyyə yalnız giriş TF-in şamı onun o tərəfində BAĞLANANDA qırılmış sayılır: canlı qiymət şamın içində
    səviyyəni keçibsə, o hələ qarşı səviyyədir."""
    closed = tfa.close if np.isfinite(tfa.close) else price
    ref = min(price, closed) if long else max(price, closed)
    return sorted((lv for lv in level_pool(tfa, higher) if (lv[0] > ref if long else lv[0] < ref)),
                  key=lambda lv: lv[0], reverse=not long)


def blocked_by_level(pool: list[tuple[float, int, str]], levels: list[tuple[float, int, str]], price: float, long: bool,
                     atr: float, p: dict) -> dict | None:
    """min_room_atr: ən yaxın qarşı səviyyə qiymətə bundan (giriş TF-in ATR-i ilə) yaxındırsa ideya verilmir.
    pool: level_pool, levels: opposite_levels. None: yol açıqdır."""
    need = float(p.get("min_room_atr") or 0) * atr
    if need <= 0 or not levels:
        return None
    level, touches, level_tf = levels[0]
    gap = max(0.0, level - price if long else price - level)
    if gap >= need:
        return None
    # Qırılandan sonra da növbəti səviyyə yaxındırsa, yol yalnız ondan sonra açılır.
    ahead = [lv[0] for lv in levels]
    break_level = next((x for x, y in zip(ahead, ahead[1:]) if abs(y - x) >= need), ahead[-1])
    # Geri çəkilmə: öz tərəfindəki səviyyələr qiymət onları keçəndən sonra özləri qarşı səviyyə olur. Ona görə giriş
    # yalnız iki qonşu səviyyənin arası hədddən böyük olan yerdə mümkündür: [aşağıdakı + hədd, yuxarıdakı] (satışda).
    back = sorted({level, *(lv[0] for lv in pool if (lv[0] < level if long else lv[0] > level))}, reverse=long)
    window = next(((x - need if long else x + need, y) for x, y in zip(back, back[1:]) if abs(y - x) >= need), None)
    return {"level": px(level), "level_tf": level_tf, "touches": touches, "gap": px(gap), "min_gap": px(need),
            "free_from": px(window[0]) if window else None, "zone": px(window[1]) if window else None,
            "break_level": px(break_level)}


def build_setups(
    results: dict[str, TFAnalysis],
    mtf: MTFResult,
    price: float,
    cfg: Config,
    fund_score: float | None,
    fund_weight: float = 1.0,
    waiting: list[Wait] | None = None,
) -> list[Setup]:
    """waiting verilibsə, qarşı səviyyəyə görə dayandırılan ideyalar ora yazılır (Wait)."""
    out: list[Setup] = []
    for h in mtf.horizons:
        p = horizon_params(cfg, h.key)
        if abs(h.score) < p.get("min_score", 30) or h.alignment < p.get("min_alignment", 0.6):
            continue
        tfa = results.get(h.setup_tf)
        if tfa is None or not tfa.ok:
            continue
        long = h.score > 0
        notes: list[str] = []
        tf_confirms = (tfa.score > 0) == long and abs(tfa.score) >= 10
        # Üslubun öz filtrləri (config.yaml: setup.by_horizon); keçmiş data yoxlaması ilə seçilir.
        if p.get("require_confirm") and not tf_confirms:
            continue
        if trend_agrees(results, p, long) is False:
            continue
        rsi = tfa.metrics.get("rsi")
        if p.get("avoid_extreme") and rsi is not None and np.isfinite(rsi) and (rsi > 70 if long else rsi < 30):
            continue
        if is_quiet(tfa, p):
            continue  # bazar sakitdir: giriş TF-in ATR-i son dövrün ən aşağı payındadır
        if not tf_confirms:
            # Qrup istiqaməti var, amma giriş TF-i hələ təsdiqləmir.
            notes.append(f"{h.setup_tf} hələ təsdiqləmir ({tfa.score:+.0f}) — geri çəkilmə/təsdiq gözləyin")

        atr = float(tfa.metrics["atr"])
        if not np.isfinite(atr) or atr <= 0:
            continue
        conf, conf_v = _confidence(h.score, h.alignment, fund_score, long, fund_weight)
        higher = results.get(p["room_tf"]) if p.get("room_tf") else None
        ahead = opposite_levels(tfa, price, long, higher)
        wall = blocked_by_level(level_pool(tfa, higher), ahead, price, long, atr, p)
        if wall is not None:
            if waiting is not None:
                waiting.append(Wait(horizon_key=h.key, horizon_name=h.name, tf=h.setup_tf,
                                    direction="ALIŞ" if long else "SATIŞ", confidence=conf, confidence_value=conf_v, **wall))
            continue
        sl_min, sl_max = p.get("sl_atr_min", 1.0) * atr, p.get("sl_atr_max", 3.0) * atr

        if long:
            supports = [lv["price"] for lv in tfa.levels.get("support", [])]
            ref = max([s for s in supports if s < price], default=price - 1.5 * atr)
            dist = float(np.clip(price - (ref - 0.25 * atr), sl_min, sl_max))
            sl = price - dist
            entry_low, entry_high = price - 0.3 * atr, price
            tp1, tp2 = price + p.get("tp1_r", 1.5) * dist, price + p.get("tp2_r", 3.0) * dist
            blockers = [lv["price"] for lv in tfa.levels.get("resistance", []) if price < lv["price"] < tp1]
            if blockers:
                notes.append(f"TP1-dən əvvəl müqavimət: {fmt(min(blockers))}")
        else:
            resist = [lv["price"] for lv in tfa.levels.get("resistance", [])]
            ref = min([r for r in resist if r > price], default=price + 1.5 * atr)
            dist = float(np.clip((ref + 0.25 * atr) - price, sl_min, sl_max))
            sl = price + dist
            entry_low, entry_high = price, price + 0.3 * atr
            tp1, tp2 = price - p.get("tp1_r", 1.5) * dist, price - p.get("tp2_r", 3.0) * dist
            blockers = [lv["price"] for lv in tfa.levels.get("support", []) if tp1 < lv["price"] < price]
            if blockers:
                notes.append(f"TP1-dən əvvəl dəstək: {fmt(max(blockers))}")

        if any("həddən artıq" in w for w in tfa.warnings):
            notes.append(f"{h.setup_tf}: " + "; ".join(w for w in tfa.warnings if "həddən artıq" in w))
        fund_agrees = None if fund_score is None or abs(fund_score) < 15 else bool((fund_score > 0) == long)
        if fund_agrees is False:
            notes.append("fundamental fon əks istiqamətdədir")

        out.append(Setup(
            horizon_key=h.key, horizon_name=h.name, tf=h.setup_tf,
            direction="ALIŞ" if long else "SATIŞ",
            entry_low=px(entry_low), entry_high=px(entry_high),
            stop_loss=px(sl), tp1=px(tp1), tp2=px(tp2),
            risk=px(dist), confidence=conf, confidence_value=conf_v, notes=notes,
            tf_confirms=bool(tf_confirms), fund_agrees=fund_agrees,
            opposite=px(ahead[0][0]) if ahead else None,
            room_atr=round(abs(ahead[0][0] - price) / atr, 2) if ahead else None,
        ))
    return out
