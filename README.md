# GoldBT — XAUUSD analiz botu

Qızıl (XAUUSD) üçün **texniki + fundamental analiz** edən bot. Nəticə hər saat **canlı saytda** yenilənir:
**https://goldbt.vercel.app**. Telegram-a yalnız qısa bildiriş və sayta link gəlir.
Ticarət əməliyyatı **açmır**. Bias, səviyyələr və ticarət ideyaları verir, qərarı siz verirsiniz.

Hər şey buludda işləyir: analiz GitHub Actions-da, sayt Vercel-də. Heç nə yükləmək lazım deyil.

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

## Sayt

Sayt hər saat (bazar açıq olanda) yenilənir və açıq səhifədə özü də 5 dəqiqədən bir yeni datanı yoxlayır.

- Ümumi qiymətləndirmə: bal, texniki və fundamental paylar, yaxın xəbər riski.
- 4 ticarət üslubu üzrə bal və uyğunluq.
- Qrafik iki görünüşdədir:
  - **Botun qrafiki** (əsas): M1…MN şamları, EMA 20/50/200, Supertrend, dəstək/müqavimət və ideyanın SL/TP xətləri. Qiymət **dəqiqədə bir canlı** yenilənir: son şam hərəkət edir, yeni şamlar əlavə olunur. Xətlər saatlıq analizlə yenilənir.
  - **TradingView:** OANDA:XAUUSD qrafiki, öz alətlərinizlə sərbəst baxmaq üçün.
- Ticarət ideyası kartında canlı məsafə: "stopa X$, TP1-ə Y$ qalır" və jurnaldakı nəticə. Kartda həmçinin giriş vəziyyəti, yoxlama siyahısı və lot hesabı var (aşağıda: "Əməliyyat açarkən").
- **İdeyaların nəticəsi (jurnal):** bot verdiyi hər ideyanı qeyd edir və sonrakı şamlarla izləyir: TP1, TP2, stop, vaxtın bitməsi. Uğur payı, orta və cəmi nəticə (R ilə), üslub üzrə cədvəl.
- **Keçmiş data yoxlaması:** botun texniki balı və ideya qaydaları keçmiş data üzərində yoxlanılır (həftədə bir). Hər TF üçün "bal sonrakı hərəkəti göstərirmi?" cavabı və hər üslub üçün ideyaların keçmiş nəticəsi.
- Bütün taymfreymlərin cədvəli; sətrə basanda həmin TF-in siqnalları, səviyyələri və konteksti açılır.
- Ticarət ideyaları, fundamental amillər, ABŞ xəbər təqvimi, son başlıqlar, pivotlar.
- Claude şərhi (gündə 4 dəfə yenilənir) və son 2 həftənin bal tarixçəsi.

Vaxtlar brauzerin yerli saatı ilə göstərilir.

### Əməliyyat açarkən

Bot əməliyyat açmır; ideyanı brokerdə özünüz açırsınız. "Ticarət ideyaları" bölməsində "Əməliyyat açmazdan əvvəl" təlimatı var, hər ideya kartı isə dəqiqədə bir canlı yenilənən köməkçi göstərir:

- **Giriş vəziyyəti:** qiymət giriş zonasındadır; zonadan ideya istiqamətində uzaqlaşıb (indi girsəniz risk/mənfəət nə olur və zonaya hansı limit order qoymaq olar); stopa tərəf çıxıb; və ya stop/TP1 artıq keçilib, yəni ideya köhnəlib.
- **Yoxlama siyahısı:** qiymət zonadadır; giriş taymfreymi təsdiqləyir; fundamental fon əks deyil; yaxın 4 saatda (və ya son 30 dəqiqədə) yüksək təsirli ABŞ xəbəri yoxdur; üslubun keçmiş data yoxlamasında orta nəticəsi müsbətdir. Bilinməyən şərt "–" ilə göstərilir və hesaba qatılmır.
- **Lot hesabı:** balansı, bir əməliyyatda risk faizini və 1 lotun neçə unsiya olduğunu (çox brokerdə 100) bir dəfə yazırsınız. Lot = balans × risk% ÷ (stop məsafəsi × lot ölçüsü), 0.01-ə aşağı yuvarlaqlaşdırılır. Kart stopda itkini, TP1-də yarısı bağlananda və TP2-də cəmi təxmini mənfəəti göstərir. Bu rəqəmlər yalnız brauzerdə (`localStorage`) saxlanır, heç yerə göndərilmir.

Kart hər saat yeni analizlə yenilənir: açdığınız əməliyyatın səviyyələrini özünüz saxlayın.

### Canlı qiymət necə işləyir

Saytda kiçik Vercel funksiyası var (`api/live`). O, Twelve Data-dan son 4 saatın 1 dəqiqəlik şamlarını alır. Açar yalnız serverdə qalır, brauzerə düşmür; yerləşdirmə zamanı GitHub Secrets-dən ötürülür, sizdən əlavə heç nə tələb olunmur.

- Cavab Vercel-in CDN-ində 1 dəqiqə saxlanır: saytı neçə nəfər açsa da, Twelve Data-ya dəqiqədə ən çox 1 sorğu gedir.
- Sayt yalnız ekranda açıq olanda və bazar açıq olanda soruşur.
- **Limit qoruyucusu:** funksiya 30 dəqiqədən bir günlük istifadəni yoxlayır. Günün qalan saatlarının analizinə lazım olan sorğu ehtiyatı qalanda canlı yenilənmə həmin gün dayanır və saytda bu barədə yazılır. Saatlıq analiz heç vaxt sorğusuz qalmır.

### İdeya jurnalının hesab qaydası

- Giriş ideyanın verildiyi andakı qiymətdir; səviyyələr ideya ilk göründüyü andakı kimi saxlanır.
- TP1-dən əvvəl stop: −1R (R, giriş ilə stop arasındakı məsafədir).
- TP1 alınanda yarısı bağlanır, stop girişə çəkilir; qalan yarısı TP2-də (+3R) və ya girişdə bağlanır.
- Eyni şamda həm stop, həm TP1 olarsa stop sayılır.
- Hər üslubun ən uzun gözləmə müddəti var (`journal.max_hours`): Scalping 24 saat, Intraday 3 gün, Swing 10 gün, Mövqe 40 gün. Sonra açıq hissə o andakı qiymətlə bağlanır.
- İdeya TP1, TP2, stopa çatanda və ya vaxtı bitəndə Telegram-a qısa bildiriş gəlir (`alerts.on_idea_result`).

## Telegram-a nə vaxt yazır

`config.yaml` → `telegram.mode`:

- `alerts` (standart): yalnız **qısa bildiriş** və sayta link. Hər saat yoxlanılır, yalnız dəyişiklik olanda gəlir:
  - ümumi bias dəyişəndə (məs. Neytral → Alış);
  - yeni ticarət ideyası yarananda;
  - jurnaldakı ideya TP1, TP2, stopa çatanda və ya vaxtı bitəndə.
- `full`: köhnə rejim. Gündə 4 dəfə (00, 07, 12, 16 UTC) qrafikli tam hesabat da gəlir.
- `off`: Telegram-a heç nə getmir, yalnız sayt.

**İstənilən an:** GitHub → Actions → "XAUUSD analiz" → **Run workflow** (mode `full`). Sayt və Claude şərhi dərhal yenilənir, Telegram-a qısa xülasə gəlir. Bunu GitHub mobil tətbiqindən də etmək olar.

Bazar bağlı olanda (həftəsonu) bot heç nə göndərmir və sayt son analizi "Bazar bağlıdır" qeydi ilə göstərir.

## Quraşdırma (təxminən 10 dəqiqə, hamısı brauzerdə)

1. **Twelve Data açarı:** [twelvedata.com](https://twelvedata.com) saytında pulsuz qeydiyyatdan keçin. Açar "API Keys" bölməsindədir.
2. **Telegram botu:**
   - Telegram-da `@BotFather`-ə `/newbot` yazın, ad verin və **token**-i götürün.
   - Yeni botunuza `/start` yazın.
   - Brauzerdə `https://api.telegram.org/bot<TOKEN>/getUpdates` ünvanını açın və `"chat":{"id": ...}` rəqəmini götürün. Bu, **chat ID**-dir. Alternativ olaraq `@userinfobot` sizin ID-nizi göstərir.
   - Kanal və ya qrupa göndərmək üçün botu ora admin kimi əlavə edin və həmin söhbətin ID-sini götürün.
3. **Claude API açarı (istəyə bağlı, AI şərhi üçün):** [Claude Console](https://console.anthropic.com) → API Keys. Açar yoxdursa, saytda "Claude şərhi" bölməsi boş qalır.
4. **Vercel tokeni (sayt üçün):** [vercel.com/account/settings/tokens](https://vercel.com/account/settings/tokens) → **Create Token**.
   - Ad: `goldbt-github`. Scope: komandanız (**Ali's projects**). Müddət: istədiyiniz kimi (məs. 1 il).
   - Token yalnız bir dəfə göstərilir, dərhal kopyalayın.
5. **GitHub Secrets:** repo → **Settings → Secrets and variables → Actions → New repository secret**. Bu adlarla əlavə edin:
   - `TWELVEDATA_API_KEY`
   - `VERCEL_TOKEN`
   - `TELEGRAM_BOT_TOKEN` və `TELEGRAM_CHAT_ID` (istəyə bağlı, bildirişlər üçün)
   - `ANTHROPIC_API_KEY` (istəyə bağlı)
6. **Sınaq:** **Actions → XAUUSD analiz → Run workflow** (mode: `full`). 2–3 dəqiqəyə sayt açılmalı, Telegram-a qısa xülasə gəlməlidir. Xəta olarsa, həmin işin logunda və "Summary" bölməsində görünəcək.

Telegram secret-ləri yoxdursa, bot Telegram-ı atlayır, sayt yenə yenilənir. `VERCEL_TOKEN` yoxdursa, sayt yerləşdirilmir.

Cədvəl (cron) yalnız repo-nun **default branch**-ində işləyir.

## Limitlər və xərc

- **Twelve Data pulsuz plan:** dəqiqədə 8, gündə 800 sorğu. Bot hər keçiddə 5 sorğu edir (gündə təxminən 120). Keçmiş data yoxlaması həftədə 3 sorğu edir. Canlı qiymət sayt açıq olduğu hər dəqiqə 1 sorğu edir; bu, gündə təxminən 10 saat canlı izləməyə çatır, sonra limit qoruyucusu canlı yenilənməni dayandırır.
- **Vercel Hobby:** pulsuzdur. Sayt gündə ən çox 24 dəfə yerləşdirilir (limit 100).
- **GitHub Actions:** açıq (public) repoda pulsuzdur. Açıq repoda 60 gün heç bir dəyişiklik olmasa, GitHub cədvəli avtomatik dayandırır. Belə olsa, Actions-da yenidən "Enable" etmək kifayətdir.
- **Claude API:** hər şərh təxminən $0.05–0.10 tutur (model `claude-opus-5-5`). Gündə 4 hesabatla ayda təxminən $5–10 edir. Ucuzlaşdırmaq üçün `config.yaml`-da `ai.model`-i `claude-sonnet-5-5` və ya `claude-haiku-5-5` edin, yaxud `full_report_hours_utc` siyahısını qısaldın.
- Kodlar açıq repoda görünür. Açarlar isə yalnız GitHub Secrets-də saxlanır və heç yerdə görünmür.

## Tənzimləmə: `config.yaml`

- `timeframes`: taymfreymlər və onların ümumi baldakı çəkisi.
- `horizons`: ticarət üslubları və ideyanın hansı TF-də qurulacağı.
- `blend`: texniki və fundamental balın payı.
- `setup`: ideya üçün minimum bal/uyğunluq, SL üçün ATR hədləri, TP üçün R nisbətləri.
- `alerts`: Claude şərhinin yenilənmə saatları və bildiriş qaydaları.
- `telegram.mode`: `alerts`, `full` və ya `off`.
- `site`: saytın ünvanı (bildirişdəki link) və tarixçənin uzunluğu.
- `ai`: model, `effort`, şərhin açıq/bağlı olması.
- `journal.max_hours`: ideya nəticəsinin ən uzun gözləmə müddəti, üslub üzrə.

## Claude Code sessiyasında istifadə

```bash
python -m goldbt analyze --mode print            # canlı analiz, ekrana çap (Telegram-a getmir)
python -m goldbt analyze --mode print --offline  # sintetik data ilə şəbəkəsiz sınaq
python -m goldbt backtest --max-age-days 0 --out bt.json   # keçmiş data yoxlaması (3 sorğu, 3–5 dəqiqə)
python -m http.server -d out/site 8000           # qurulmuş saytı lokal açmaq
python -m pytest -q                              # testlər
```

## Problemlər və həlli

| Əlamət | Səbəb / həll |
|---|---|
| Logda `Twelve Data ... 401 apikey parameter is incorrect` | `TWELVEDATA_API_KEY` səhvdir. Yalnız açarın özünü yapışdırın, boşluq və "apikey" sözü olmadan. |
| `sendMessage: 400 chat not found` | Bota əvvəlcə `/start` yazın. Kanal üçün botu admin edin, ID `-100...` ilə başlamalıdır. |
| `sendMessage: 401 Unauthorized` | `TELEGRAM_BOT_TOKEN` səhvdir. BotFather-dən yenidən götürün. |
| Saytda "Claude şərhi" boşdur | `ANTHROPIC_API_KEY` yoxdur və ya etibarsızdır; logda səbəb yazılır. Şərh yalnız 00/07/12/16 UTC-də və əl ilə `full` keçiddə yazılır. |
| "Saytı Vercel-ə yerləşdir" addımı atlanıb (skipped) | `VERCEL_TOKEN` secret-i yoxdur, yaxud bazar bağlıdır və dəyişiklik yoxdur. |
| Vercel addımında `The specified token is not valid` | Token səhvdir və ya müddəti bitib. Vercel-də yenisini yaradıb secret-i yeniləyin. |
| Sayt Vercel giriş səhifəsi göstərir | `goldbt.vercel.app` ünvanını açın. `goldbt-xxxx.vercel.app` kimi ayrıca yerləşdirmə linkləri qorunur, əsas ünvan açıqdır. |
| Saytda "Canlı qiymət müvəqqəti alınmadı" | Twelve Data dəqiqəlik limiti və ya qısa fasilə; sayt dəqiqə sonra özü yenidən yoxlayır. |
| Saytda "Canlı yenilənmə bu gün üçün dayandırılıb" | Günlük 800 sorğunun qalanı saatlıq analizə saxlanılır. Növbəti UTC günü canlı yenilənmə özü bərpa olunur. |
| Fundamental bölmədə "... alınmadı" | Mənbə müvəqqəti cavab vermir; növbəti keçiddə özü düzələcək. |
| Xəbərlərin altında "Təqvim mənbəsi bu dəfə cavab vermədi; ... nüsxə göstərilir" | ForexFactory təqvimi sorğuya cavab vermədi (adətən 429, çox sorğu). Bu həftənin son alınmış nüsxəsi göstərilir; cədvəl düzgündür, yalnız yeni çıxmış faktiki rəqəmlər olmaya bilər. Bot təqvimi ən çox saatda bir dəfə soruşur. |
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
  site/          build.py (data/*.json), static/ (index.html, style.css, app.js, api/live.js, qrafik kitabxanası)
  journal.py     ideya jurnalı (nəticənin izlənməsi)
  backtest.py    keçmiş data yoxlaması
  analysis.py, state.py, cli.py
.github/workflows/analyze.yml   cədvəl, həftəlik yoxlama, analiz, Vercel-ə yerləşdirmə
.github/workflows/ci.yml        testlər
```

> ⚠️ Bu bot maliyyə məsləhəti vermir. İndikatorlar keçmiş qiymətə əsaslanır və gələcəyi zəmanət etmir. Ticarət qərarı və risk sizindir.
