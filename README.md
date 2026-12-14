# GoldBT — XAUUSD analiz botu

Qızıl (XAUUSD) üçün **texniki + fundamental analiz** edən və nəticəni **Telegram-a** göndərən bot.
Ticarət əməliyyatı **açmır**. Bias, səviyyələr və ticarət ideyaları verir, qərarı siz verirsiniz.

Hər şey buludda işləyir: kod və cədvəl GitHub-dadır (GitHub Actions), heç nə yükləmək lazım deyil.

## Nə edir

**Texniki analiz: 9 taymfreym (M1, M5, M15, M30, H1, H4, D1, W1, MN)**

| Kateqoriya | İndikatorlar | Baldakı payı |
|---|---|---|
| Trend | EMA 20/50/200 sırası, EMA200 mövqeyi, Supertrend, Ichimoku buludu, ADX/DMI | 40% |
| Momentum | RSI(14), MACD histoqramı, Stoch RSI | 30% |
| Struktur | HH/HL–LH/LL, struktur qırılması (BOS), Donchian(20), RSI divergensiyası | 30% |
| Kontekst | ATR, Bollinger/Keltner sıxılması, S/R zonaları, Fibonacci, günlük/həftəlik/aylıq pivotlar | — |

- Hər taymfreym −100…+100 bal alır: Güclü satış / Satış / Neytral / Alış / Güclü alış.
- Taymfreymlər çəkili birləşdirilir: böyük TF-lərin çəkisi daha çoxdur.
- Ayrıca 4 ticarət üslubu üzrə bal: **Scalping** (M1–M15), **Intraday** (M15–H4), **Swing** (H4–W1), **Mövqe** (D1–MN).
- Üslubun balı güclü olanda və TF-lər eyni istiqamətdə olanda **ticarət ideyası** verilir: giriş zonası, SL (struktur + ATR), TP1/TP2 (1.5R / 3R) və etibarlılıq dərəcəsi.

**Fundamental analiz** (açarsız, açıq mənbələr)

| Amil | Mənbə | Qızıla təsiri |
|---|---|---|
| 10 illik real gəlirlik (TIPS) | FRED DFII10 | düşürsə, müsbət |
| Dollar indeksi (geniş) | FRED DTWEXBGS | zəifləyirsə, müsbət |
| 2 illik gəlirlik (FED gözləntisi) | FRED DGS2 | düşürsə, müsbət |
| İnflyasiya gözləntisi (breakeven) | FRED T10YIE | artırsa, müsbət |
| VIX (qorxu indeksi) | FRED VIXCLS | yüksəkdirsə, müsbət |
| CFTC COT (managed money) | CFTC | axın istiqaməti + həddən artıq mövqe (kontrarian) |
| İqtisadi təqvim (USD, yüksək təsir) | ForexFactory | yaxın 4 saatda xəbər varsa, risk xəbərdarlığı |
| Xəbər başlıqları | Google News | AI şərhi üçün kontekst |

**Ümumi bias** = 65% texniki + 35% fundamental (`config.yaml`-da dəyişdirilə bilər).

**AI şərhi:** Claude bütün rəqəmləri Azərbaycan dilində qısa şərhə çevirir: ümumi mənzərə, fundamental fon, texniki vəziyyət, ssenarilər və risklər.

## Telegram-a nə vaxt yazır

- **Tam hesabat** (qrafik + bütün bölmələr + AI şərhi) hər gün 00:00, 07:00, 12:00 və 16:00 UTC-də.
- **Qısa bildiriş** hər saat yoxlanılır və yalnız dəyişiklik olanda göndərilir:
  - ümumi bias dəyişəndə (məs. Neytral → Alış);
  - yeni ticarət ideyası yarananda.
- **İstənilən an:** GitHub → Actions → "XAUUSD analiz" → **Run workflow**. Bunu GitHub mobil tətbiqindən də etmək olar.
- Bazar bağlı olanda (həftəsonu) bot heç nə göndərmir.

## Quraşdırma (təxminən 10 dəqiqə, hamısı brauzerdə)

1. **Twelve Data açarı:** [twelvedata.com](https://twelvedata.com) saytında pulsuz qeydiyyatdan keçin. Açar "API Keys" bölməsindədir.
2. **Telegram botu:**
   - Telegram-da `@BotFather`-ə `/newbot` yazın, ad verin və **token**-i götürün.
   - Yeni botunuza `/start` yazın.
   - Brauzerdə `https://api.telegram.org/bot<TOKEN>/getUpdates` ünvanını açın və `"chat":{"id": ...}` rəqəmini götürün. Bu, **chat ID**-dir. Alternativ olaraq `@userinfobot` sizin ID-nizi göstərir.
   - Kanal və ya qrupa göndərmək üçün botu ora admin kimi əlavə edin və həmin söhbətin ID-sini götürün.
3. **Claude API açarı (istəyə bağlı, AI şərhi üçün):** [Claude Console](https://console.anthropic.com) → API Keys. Açar yoxdursa, hesabat AI şərhi olmadan gəlir.
4. **GitHub Secrets:** repo → **Settings → Secrets and variables → Actions → New repository secret**. Bu adlarla əlavə edin:
   - `TWELVEDATA_API_KEY`
   - `TELEGRAM_BOT_TOKEN`
   - `TELEGRAM_CHAT_ID`
   - `ANTHROPIC_API_KEY` (istəyə bağlı)
5. **Sınaq:** **Actions → XAUUSD analiz → Run workflow** (mode: `full`). 1–2 dəqiqəyə Telegram-a hesabat gəlməlidir. Xəta olarsa, həmin işin logunda və "Summary" bölməsində görünəcək.

Cədvəl (cron) yalnız repo-nun **default branch**-ində işləyir.

## Limitlər və xərc

- **Twelve Data pulsuz plan:** dəqiqədə 8, gündə 800 sorğu. Bot hər keçiddə 5 sorğu edir (gündə təxminən 120).
- **GitHub Actions:** açıq (public) repoda pulsuzdur. Açıq repoda 60 gün heç bir dəyişiklik olmasa, GitHub cədvəli avtomatik dayandırır. Belə olsa, Actions-da yenidən "Enable" etmək kifayətdir.
- **Claude API:** hər tam hesabat təxminən $0.05–0.10 tutur (model `claude-opus-5-5`). Gündə 4 hesabatla ayda təxminən $5–10 edir. Ucuzlaşdırmaq üçün `config.yaml`-da `ai.model`-i `claude-sonnet-5-5` və ya `claude-haiku-5-5` edin, yaxud `full_report_hours_utc` siyahısını qısaldın.
- Kodlar açıq repoda görünür. Açarlar isə yalnız GitHub Secrets-də saxlanır və heç yerdə görünmür.

## Tənzimləmə: `config.yaml`

- `timeframes`: taymfreymlər və onların ümumi baldakı çəkisi.
- `horizons`: ticarət üslubları və ideyanın hansı TF-də qurulacağı.
- `blend`: texniki və fundamental balın payı.
- `setup`: ideya üçün minimum bal/uyğunluq, SL üçün ATR hədləri, TP üçün R nisbətləri.
- `alerts`: tam hesabat saatları və bildiriş qaydaları.
- `ai`: model, `effort`, şərhin açıq/bağlı olması.

## Claude Code sessiyasında istifadə

```bash
python -m goldbt analyze --mode print            # canlı analiz, ekrana çap (Telegram-a getmir)
python -m goldbt analyze --mode print --offline  # sintetik data ilə şəbəkəsiz sınaq
python -m pytest -q                              # testlər
```

## Problemlər və həlli

| Əlamət | Səbəb / həll |
|---|---|
| Logda `Twelve Data ... 401 apikey parameter is incorrect` | `TWELVEDATA_API_KEY` səhvdir. Yalnız açarın özünü yapışdırın, boşluq və "apikey" sözü olmadan. |
| `sendMessage: 400 chat not found` | Bota əvvəlcə `/start` yazın. Kanal üçün botu admin edin, ID `-100...` ilə başlamalıdır. |
| `sendMessage: 401 Unauthorized` | `TELEGRAM_BOT_TOKEN` səhvdir. BotFather-dən yenidən götürün. |
| Hesabatda "AI şərhi" yoxdur | `ANTHROPIC_API_KEY` yoxdur və ya etibarsızdır; logda səbəb yazılır. |
| Fundamental bölmədə "... alınmadı" | Mənbə müvəqqəti cavab vermir; növbəti keçiddə özü düzələcək. |
| Actions-da "XAUUSD analiz" görünmür | Workflow faylı default branch-də olmalıdır. Actions səhifəsində "I understand my workflows, go ahead and enable them" düyməsi çıxarsa, onu basın. |

## Struktur

```
src/goldbt/
  data/          twelvedata.py (qiymət), macro_sources.py (FRED, COT, təqvim, xəbər), candles.py (TF yığılması)
  technical/     indicators.py, structure.py, scoring.py (TF balı), mtf.py (konfluens), setup.py (ideyalar)
  fundamental/   macro.py (fundamental bal)
  ai/            commentary.py (Claude şərhi)
  report/        telegram_msg.py (mesaj), chart.py (qrafik)
  notify/        telegram.py
  analysis.py, state.py, cli.py
.github/workflows/analyze.yml   cədvəl + əl ilə işə salma
.github/workflows/ci.yml        testlər
```

> ⚠️ Bu bot maliyyə məsləhəti vermir. İndikatorlar keçmiş qiymətə əsaslanır və gələcəyi zəmanət etmir. Ticarət qərarı və risk sizindir.
