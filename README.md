# GoldBT — XAUUSD və EUR/USD analiz botu

Qızıl (XAUUSD) və EUR/USD üçün **texniki + fundamental analiz** edən bot. Analizi saytdakı **"Yeni analiz et"** düyməsi ilə
başladırsınız, nəticə 2–3 dəqiqəyə **canlı saytda** görünür: **https://goldbt.vercel.app**.
Telegram-a yalnız qısa bildiriş və sayta link gəlir.
Ticarət əməliyyatı **açmır**. Bias, səviyyələr və ticarət ideyaları verir, qərarı siz verirsiniz.

Hər şey buludda işləyir: analiz GitHub Actions-da, sayt Vercel-də. Heç nə yükləmək lazım deyil.

## İki alət: XAUUSD və EUR/USD

Sayt bir, sistem iki: hər alətin öz ayarları (`config.yaml` qızıl, `config.eurusd.yaml` EUR/USD), datası, vəziyyəti, ideya jurnalı, keçmiş data yoxlaması və əməliyyatları var.

- **Seçim:** səhifənin başlığında **XAU/USD | EUR/USD**, hər birinin altında rejimi (online, izləmədə, offline). Seçim səhifəni həmin alətlə yenidən açır (ünvan: `goldbt.vercel.app/?pair=eurusd`). Sayt açılanda online alət göstərilir. Bir alətin qrafiki, rəqəmləri və taymerləri digərinə keçmir.
- **Online, offline və izləmə** (aşağıda) hansı alət üçün ideya, canlı qiymət və analiz olduğunu təyin edir.
- **"Yeni analiz et"** baxdığınız aləti analiz edir (offline alət üçün düymə bağlıdır). Analizlər növbə ilə gedir: bir alətin analizi gedərkən digəri üçün düymə gözləyir və "… analizi gedir" yazır. GitHub-da **Run workflow** pəncərəsində `pair` seçilir.
- **Əməliyyatlarınız alətə bağlıdır:** EUR/USD səhifəsində əlavə edilən əməliyyat yalnız orada görünür və EUR/USD qiyməti ilə hesablanır. Əvvəl yazılmış əməliyyatlar qızıla aiddir.
- **Qarışmaya qarşı qoruma:** hər faylda alətin simvolu yazılır və sayt onu yoxlayır; qiymət alətin mümkün aralığından kənardadırsa (qızıl 500–20000, EUR/USD 0.5–2.5), data göstərilmir. Canlı qiymət funksiyası yalnız siyahıdakı alətləri qəbul edir və hər alətin cavabını ayrıca saxlayır.
- **Bir alətin analizi digərinin datasını silmir:** sayt bütövlükdə yerləşdirilir, ona görə digər alətin son datası canlı saytdan dəyişmədən götürülür. Götürmək alınmasa, sayt yerləşdirilmir (köhnə versiya qalır).

### Online, offline və izləmə

Bir anda yalnız bir alət **online** olur, onu siz seçirsiniz. Standart: qızıl.

| Rejim | Nə vaxt | İdeyalar | Canlı qiymət | "Yeni analiz et" |
|---|---|---|---|---|
| **Online** | siz seçdiniz | göstərilir | 30 saniyədən bir | işləyir |
| **İzləmədə** | offline, amma açıq əməliyyatınız var | gizlidir | 15 dəqiqədən bir | işləyir (plan yoxlaması üçün) |
| **Offline** | qalan hallar | gizlidir | yoxdur | bağlıdır |

- **Aləti online etmək:** həmin alətin səhifəsinə keçin, yuxarıdakı zolaqda **Online et** düyməsini basın. Əvvəlki online alət açıq əməliyyatı varsa izləməyə, yoxsa offline keçir. Seçim analiz kodu yazılmış bütün cihazlarınızda eyni olur.
- **Offline alətin** son analizi (bal, qrafik, makro) baxmaq üçün qalır; yuxarıdakı zolaq "Offline-dır: son analiz …" yazır.
- **İzləmə:** məsələn, qızılda günlərlə açıq qalan Swing əməliyyatı var, siz isə EUR/USD-yə baxırsınız. EUR/USD online olur, qızıl izləməyə keçir. EUR/USD səhifəsinin yuxarısında qızıl əməliyyatlarının qısa vəziyyəti görünür: qızılın öz qiyməti, nəticə, stopa və TP-yə məsafə, "stop keçilib" xəbərdarlığı. Qızıl səhifəsində əməliyyatın plan yoxlaması əvvəlki kimi işləyir. Əməliyyat bağlananda qızıl özü offline olur.
- İzləmə qiyməti həftə sonu (bazar bağlı olanda) soruşulmur. Bir qızıl əməliyyatının izlənməsi saatda ən çox 4 kredit xərcləyir.

**EUR/USD hazırda (3-cü mərhələ):**

- Texniki analiz qızılla eynidir: 9 taymfreym, üslublar, ideyalar, izləyici. Qiymətlər 5 rəqəmlə göstərilir.
- Intraday və Swing ideyalarının qaydaları EUR/USD-nin öz keçmiş data araşdırması ilə seçilib və qızıldakından fərqlidir (`config.eurusd.yaml`; rəqəmlər aşağıda, "EUR/USD araşdırması" bölməsində).
- Fundamental balın öz modeli var: faiz fərqi, FED və ECB gözləntisi, Euro FX üzrə COT (aşağıda, "EUR/USD-nin fundamental modeli"). Fundamental bölmədə ABŞ və avrozona üzrə yüksək təsirli xəbərlər və EUR/USD başlıqları da göstərilir.
- Məbləğlər dollarladır: 0.01 lot = 1000 avro, yəni 0.01 lotda 1 pip (0.0001) = 0.10$. Məsafələr pip-lə yazılır. Marja = giriş × lot × 100 000 / 300.
- **Tövsiyə olunan lot** (ideya kartının lot seçicisində və əməliyyat formasında): qızılda 0.01 lotla eyni dollar riski verən lot, hazırda təxminən 0.12–0.14. Aşağıda: "Lot seçici".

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
- Üslubun balı güclü olanda və TF-lər eyni istiqamətdə olanda **ticarət ideyası** verilir: giriş zonası, SL (struktur + ATR), TP1/TP2 (1.5R / 3R; EUR/USD Intraday-də 1R / 2R) və etibarlılıq dərəcəsi.
- **Həftə sonu barları atılır.** Qızıl bazarı Nyu-York vaxtı ilə cümə 17:00-dan bazar 18:00-a qədər bağlıdır, amma Twelve Data bu saatlarda da düz barlar verir. Onlar EMA, ATR, ADX və strukturu təhrif edirdi: bazar ertəsi M15-də son 300 barın 196-sı belə idi. İndi analiz, keçmiş data yoxlaması və qrafik yalnız ticarət saatlarına görədir. Bazar ertəsi səhər də kifayət qədər bar qalsın deyə M1 5000, M5 2000 bar çəkilir; kredit sorğu başınadır, bar sayından asılı deyil.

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

**EUR/USD-nin fundamental modeli** (açarsız; müsbət bal = avro dollara qarşı güclənir)

| Amil | Mənbə | EUR/USD-yə təsiri | Çəki |
|---|---|---|---|
| ABŞ–avrozona 2 illik faiz fərqi, 20 iş günlük dəyişmə | FRED DGS2, ECB (AAA reytinqli dövlət istiqrazları, əsasən Almaniya) | fərq daralırsa, müsbət | 35% |
| FED və ECB gözləntisi: 2 illik gəlirliyin cari faizdən fərqi | FRED DFF, ECBDFR, DGS2; ECB | bazar ECB-dən nisbətən sərt siyasət gözləyirsə, müsbət | 25% |
| CFTC COT, Euro FX: spekulyantların xalis mövqeyi 3 illik normaya görə | CFTC (Legacy, qeyri-kommersiya) | normadan çox alışdadırlarsa, müsbət | 40% |
| İqtisadi təqvim (USD və EUR, yüksək təsir) | ForexFactory | yaxın 4 saatda xəbər varsa, risk xəbərdarlığı | — |

Model 2008–2026 datasında yoxlanılıb: üst-üstə düşməyən 20 günlük pəncərələr (224), bölgü dekabr 2017. Bal sonrakı 20 gündə EUR/USD-nin dəyişməsi ilə hər iki yarıda eyni istiqamətdədir: korrelyasiya +0.12 / +0.22; 10 gündə +0.11 / +0.10, 60 gündə +0.21 / +0.17. Bal ≥ +25 olanda sonrakı 20 gündə orta hesabla +27 / +38 pip, ≤ −25 olanda −84 / −79 pip olub. Bu, zəif, amma ardıcıl fondur; giriş anını göstərmir.

- **COT qızıldakı kimi kontrarian deyil:** EUR/USD-də spekulyantların mövqe istiqaməti sonrakı 1–3 ayda davam edib, ifrat mövqelərdə də (korrelyasiya +0.19 / +0.12).
- **Faiz fərqi və gözlənti** təkbaşına zəifdir (fərq −0.01 / +0.18, gözlənti +0.03 / +0.09), amma COT ilə birlikdə balı hər iki yarıda yaxşılaşdırır.
- **Daxil edilməyib:** VIX (yarılar arasında ziddiyyətli: +0.02 / −0.17), dollar indeksi (yarısından çoxu elə avrodur), ABŞ 2 illik gəlirliyi təkbaşına (−0.08 / +0.01).
- ECB mənbəyi cavab verməsə faiz fərqi və gözlənti çıxır, bal yalnız COT-dan hesablanır. Fundamental bölmədə "ECB: avrozonanın 2 illik gəlirliyi alınmadı" yazılır.

**Ümumi bias** = 65% texniki + 35% fundamental (`config.yaml` və `config.eurusd.yaml`-da dəyişdirilə bilər).

**AI şərhi:** Claude bütün rəqəmləri Azərbaycan dilində qısa şərhə çevirir: ümumi mənzərə, fundamental fon, texniki vəziyyət, ssenarilər və risklər.

## Sayt

Bot özü (cədvəllə) analiz etmir: yeni analiz üçün "Qrafik" bölməsində, qrafikin altındakı **"Yeni analiz et"** düyməsini basın
(aşağıda: "Analiz düyməsi"). Açıq səhifə 5 dəqiqədən bir yeni datanı da yoxlayır, başqa cihazdan başladılan analiz də görünür.

Səhifənin yuxarısında ümumi qiymətləndirmə və ticarət üslubları var. Onların altında, qrafikin üstündə **bölmə tabları** var: Qrafik, İdeyalar, Fundamental, Yoxlama.
Tab dəyişəndə yalnız qrafikin yerindəki məzmun dəyişir, yuxarı-aşağı sürüşdürmək lazım olmur. İdeyalar tabında hazırkı ideyaların sayı yazılır.
Səhifə həmişə Qrafik tabı ilə açılır. Qrafik tabında həmçinin pivotlar və son 2 həftənin tarixçəsi var. Claude şərhi yalnız açar olanda görünür.
Qrafikin altında ideyaların qısa siyahısı (giriş, SL, TP) göstərilir: sətrə basanda ideyanın taymfreymi açılır.
İdeya kartındakı "… qrafikində göstər" düyməsi də birbaşa Qrafik tabına keçir.
Bölməyə birbaşa keçid ünvanın sonuna yazılır (məs. `goldbt.vercel.app/#ideyalar`). Tablar arasında klaviaturada ← → oxları ilə keçmək olar.

- Ümumi qiymətləndirmə: bal, texniki və fundamental paylar, yaxın xəbər riski.
- 4 ticarət üslubu üzrə bal və uyğunluq.
- Qrafik iki görünüşdədir:
  - **Botun qrafiki** (əsas): M1…MN şamları. Qiymət **30 saniyədə bir canlı** yenilənir: son şam hərəkət edir, yeni şamlar əlavə olunur. Xətlər, səviyyələr və ballar isə hər analizlə yenilənir.
    - **Qatlar:** qrafikin altındakı düymələr həm izah, həm açar-söndürəndir. Bunlar EMA 20, EMA 50, EMA 200, Supertrend (əvvəlcə bağlıdır), RSI 14, Səviyyələr və həmin taymfreymin ideyasıdır. Seçim yadda qalır; analiz kodu yazılıbsa, bütün cihazlarda eynidir. EMA, Supertrend və RSI düymələrində kursorun altındakı şamın dəyəri yazılır. "Xətlər nəyi göstərir" bölməsi hər xətti sadə dillə izah edir.
    - **RSI 14** şamların altında ayrıca paneldədir (0–100). Qırmızı qırıq xətt 70 (həddən artıq alınıb), yaşıl qırıq xətt 30 (həddən artıq satılıb), nöqtəli xətt 50-dir. Analizdəki RSI ilə eynidir. Son şamın RSI-ı canlı qiymətlə yenilənir: sayt son bağlanmış şamın Wilder ortalamalarından (`candles.json`: `rsi_avg`) hesablayır. Düymədəki rəqəm 70-dən yuxarı qırmızı, 30-dan aşağı yaşıl olur. RSI bağlananda panel silinir və şamlar bütün yeri tutur.
    - **Səviyyələr** nazik zona kimi çəkilir, adı və qiyməti solda yazılır. Hər tərəfdən ən yaxın ikisi göstərilir.
    - **İdeya** analiz anından başlayan qutudur: boz zolaq giriş aralığı, qırmızı sahə risk (SL-ə qədər), yaşıl sahə hədəf (TP1 qırıq, TP2 bərk xətt). SL/TP yazıları qutunun sağındadır. Ekrandan kənarda qalan səviyyə ox ilə (↑/↓) göstərilir.
    - **Sağdakı qiymət şkalasında** yalnız cari qiymət (qızılı) və sizin əməliyyatınızın giriş/SL/TP rəqəmləri var. Etiketlər artıq bir-birinin üstünə yığılmır.
    - **Həftə sonu:** bazar bağlı olan saatlar (Nyu-York vaxtı ilə cümə 17:00 – bazar 18:00) gündaxili qrafikdə göstərilmir (analizdə də atılır, yuxarıya baxın).
  - **TradingView:** seçilmiş alətin qrafiki (OANDA:XAUUSD və ya OANDA:EURUSD), öz alətlərinizlə sərbəst baxmaq üçün.
- Ticarət ideyası kartında canlı məsafə: "stopa X$, TP1-ə Y$ qalır" (EUR/USD-də pip-lə). Kartda həmçinin giriş vəziyyəti və yoxlama siyahısı var (aşağıda: "Əməliyyat açarkən").
- **Mənim əməliyyatlarım:** Qrafik bölməsində, qrafikin altında "Əməliyyat əlavə et" düyməsi ilə brokerdə açdığınız hər əməliyyatın giriş, SL, TP-sini və üslubunu yazırsınız; bir neçə açıq əməliyyat ola bilər. Seçdiyiniz əməliyyatın xətləri qrafikdə görünür, zərər/mənfəət nisbəti, hazırkı nəticə və marja (hesab 1:300) hesablanır, izləyici son analizin planı pozub-pozmadığını göstərir. Bağlanan əməliyyatlar tarixçəyə keçir.
- **Keçmiş data yoxlaması:** botun texniki balı və ideya qaydaları keçmiş data üzərində yoxlanılır (həftədə bir). Hər TF üçün "bal sonrakı hərəkəti göstərirmi?" cavabı və hər üslub üçün ideyaların keçmiş nəticəsi.
- Bütün taymfreymlərin cədvəli; sətrə basanda həmin TF-in siqnalları, səviyyələri və konteksti açılır.
- Ticarət ideyaları, fundamental amillər, xəbər təqvimi (qızıl: ABŞ, EUR/USD: ABŞ və Avrozona), son başlıqlar, pivotlar.
- Son 2 həftənin bal tarixçəsi. Claude şərhi bölməsi yalnız açar varsa görünür və hər analizdə yenilənir; açar yoxdursa gizlidir.

Vaxtlar brauzerin yerli saatı ilə göstərilir.

### Əməliyyat açarkən

Bot əməliyyat açmır; ideyanı brokerdə özünüz açırsınız. "İdeyalar" bölməsində "Əməliyyat açmazdan əvvəl" təlimatı var, hər ideya kartı isə 30 saniyədə bir canlı yenilənən köməkçi göstərir:

- **Giriş vəziyyəti:** qiymət giriş zonasındadır; zonadan ideya istiqamətində uzaqlaşıb (indi girsəniz risk/mənfəət nə olur və zonaya hansı limit order qoymaq olar); stopa tərəf çıxıb; və ya stop/TP1 artıq keçilib, yəni ideya köhnəlib.
- **Yoxlama siyahısı:** qiymət zonadadır; giriş taymfreymi təsdiqləyir; fundamental fon əks deyil; yaxın 4 saatda (və ya son 30 dəqiqədə) yüksək təsirli ABŞ xəbəri yoxdur; üslubun keçmiş data yoxlamasında orta nəticəsi müsbətdir. Bilinməyən şərt "–" ilə göstərilir və hesaba qatılmır.
- **Lot seçici:** kartda "Lot" xanası və − / + düymələri var. Lotu azaldıb-artırdıqca və ya yazdıqca stop, TP1, TP2, marja (1:300) və 1 pip-in (qızılda 1$ tərpənişin) dollarla dəyəri dərhal dəyişir. Seçici qızılda 0.01-dən, EUR/USD-də **tövsiyə olunan lotdan** başlayır; yanında tövsiyə yazılır, lotu dəyişəndə "Tövsiyəyə qaytar" çıxır.
  - Məsələn, EUR/USD Scalping ideyası: 0.12 lotla stop −14.64$, TP1 +22.98$, TP2 +44.82$; 0.05 lotla isə stop −6.10$, TP1 +9.58$, TP2 +18.68$.
  - Seçim yalnız baxmaq üçündür: yeni analizdə kart yenilənəndə qalır, səhifə yenilənəndə tövsiyəyə qayıdır. Kartın altındakı "Əməliyyat əlavə et" basılanda forma həmin kartın üslubu və seçdiyiniz lotla açılır.
  - Səbəb: EUR/USD-də 0.01 lot 1000 avrodur və 1 pip cəmi 0.10$ edir, ona görə 0.01 lotla stop və TP məbləğləri qızıldakından təxminən 13 dəfə kiçik olur.
  - Hesablama: hər iki alətin eyni taymfreymdəki (ideyanın giriş TF-i) ATR-i, yəni orta şam hərəkəti, müqayisə olunur. Lot = 0.01 × (qızılın ATR-i × 1 unsiya) / (EUR/USD-nin ATR-i × 1000 avro), 0.01-ə yuvarlanır. Stop ATR-ə görə qoyulduğu üçün bu lotla stop, TP və adi tərpəniş dollarla qızılın 0.01 lotuna yaxın olur. 17 dekabr 2026-da: M15 0.12, H1 0.13, H4 və D1 0.14.
  - Qızılın ATR-i onun son analizindən (`data/xauusd/latest.json`) götürülür. Qızıl heç analiz olunmayıbsa, tövsiyə göstərilmir və məbləğlər 0.01 lotla yazılır.
  - Bu, riski qızıldakı kimi saxlamaq üçün tövsiyədir, məcburi deyil: hesabınıza görə seçicidə daha kiçik və ya böyük lot seçə bilərsiniz.
Əməliyyatdan əvvəl analizi düymə ilə yeniləyin. Kart hər yeni analizlə dəyişir, ona görə açdığınız əməliyyatı Qrafik bölməsindəki **"Mənim əməliyyatlarım"** hissəsinə yazın (kartdakı keçid formanı açır):

- **Əlavə et:** "Əməliyyat əlavə et" düyməsi formanı açır: giriş, Stop Loss, Take Profit, **lot** və üslub. Lot brokerdə açdığınız həcmdir (0.01–100, 0.01 addımla). Qızılda standart 0.01-dir, EUR/USD-də forma tövsiyə olunan lotla açılır və altında tövsiyə yazılır; lotu özünüz dəyişməyincə üslubu dəyişəndə lot da həmin üslubun tövsiyəsinə keçir. Lotu brokerdəki ilə eyni yazın. İstiqamət TP-dən bilinir: TP girişdən yuxarıdadırsa alış, aşağıdadırsa satış. Yazdıqca xətlər qrafikdə görünür və zərər/mənfəət nisbəti hesablanır; rəqəm səhvdirsə (SL TP-nin o biri tərəfində deyil, qiymətdən çox uzaqdır), forma bunu deyir və əməliyyat saxlanmır.
- **Bir neçə əməliyyat:** hər açıq əməliyyat bir sətirdir: istiqamət, səviyyələr, lot, hazırkı nəticə ($ və R) və izləyicinin qısa hökmü. Sətrə basanda o açılır və onun xətləri qrafikdə görünür: ağ qırıq xətt giriş, qırmızı və yaşıl qırıq xətlər SL və TP-dir, rəqəmləri sağdakı şkaladadır. Qrafikin miqyası xətlər sığacaq qədər genişlənir.
- Açılan sətirdə: mümkün zərər və mənfəət (əməliyyatın öz lotu ilə, $; 0.01 lot qızılda 1 unsiya, EUR/USD-də 1000 avrodur), **zərər/mənfəət nisbəti** (məs. 1 : 2.33; bu leverec deyil), hazırkı nəticə, **marja** (1:300 hesab üçün: qızılda giriş × lot × 100 / 300, EUR/USD-də giriş × lot × 100 000 / 300), stopa/TP-yə qalan məsafə və izləyici. Canlı qiymətlə 30 saniyədə bir yenilənir.
- **Düzəlt:** stopu girişə (zərərsiz) və ya mənfəətə çəkəndə, TP-ni və ya lotu dəyişəndə. Lot əlavə olunmazdan əvvəl yazılmış əməliyyatlar 0.01 lot sayılır: EUR/USD-ni başqa lotla açmısınızsa, "Düzəlt" ilə lotu yazın. Stop zərər tərəfindən çıxanda R əvvəlki stop məsafəsi ilə ölçülməyə davam edir.
- **Bağlandı:** brokerdə bağlanan əməliyyatın çıxış qiyməti yazılır (SL və TP düymələri qiyməti bir toxunuşla doldurur), əməliyyat tarixçəyə keçir.
- **Tarixçə:** bağlanmış əməliyyatlar, ən yenisi yuxarıda: tarix, istiqamət, giriş → çıxış (TP-də, stopda və ya əl ilə), lot, nəticə ($ və R). Yuxarıda cəmi: say, mənfəətli/zərərli, cəmi nəticə (hər əməliyyat öz lotu ilə). Səhv yazılanı "Sil" ilə silmək olar.
- **Bütün cihazlarda eyni:** hər cihazda (noutbuk, telefon, başqa brauzer) bir dəfə analiz kodunu yazın: "Mənim əməliyyatlarım" başlığının altında **"Kodu yaz"**. Kod "Yeni analiz et" düyməsinin kodudur (`ANALYZE_CODE`); düymə ilə artıq analiz başlatmısınızsa, həmin cihazda kod yadda saxlanıb və heç nə yazmaq lazım deyil. Bundan sonra açıq əməliyyatlar, tarixçə, qrafikin qatları və görünüşü (botun qrafiki və ya TradingView) bütün cihazlarda eynidir. Başlığın altında "Bütün cihazlarınızda eynidir. Son eyniləşdirmə: …" yazılır.
  - Dəyişiklik 1–2 saniyəyə serverə gedir. Digər cihaz onu səhifəni açanda, başqa tabdan və ya proqramdan səhifəyə qayıdanda və səhifə açıq qalanda 5 dəqiqədə bir alır.
  - İki cihazda eyni əməliyyat dəyişdirilibsə, sonra dəyişdirilən qalır. Silinən əməliyyat başqa cihazdan geri qayıtmır.
  - İnternet yoxdursa və ya server cavab vermirsə, dəyişiklik cihazda saxlanır. Sayt özü yenidən cəhd edir (3 saniyədən 2 dəqiqəyə qədər artan fasilələrlə), internet qayıdanda isə dərhal göndərir. Xəta yalnız ardıcıl iki cəhd alınmayanda, səbəbi ilə birlikdə göstərilir.
  - Harada saxlanır: saytın serverində (`api/sync`) Vercel Blob-un **özəl** yaddaşında. Oxumaq da, yazmaq da yalnız kodla mümkündür; yaddaşın açarı (`BLOB_READ_WRITE_TOKEN`) Vercel-də layihəyə avtomatik əlavə olunub və brauzerə düşmür. Kod yazılmayan cihazda əməliyyatlar əvvəlki kimi yalnız həmin brauzerdə (`localStorage`) qalır.
  - Köhnə formada yazılmış əməliyyat avtomatik siyahıya köçürülür.

**İzləyici.** Yeni analiz açıq əməliyyatın əleyhinə görünəndə bu, hər dəfə çıxmaq lazımdır demək deyil. "Üslub" seçimi əməliyyatı nə qədər saxlayacağınızdır (Intraday H1, Swing H4, Mövqe D1). Son analiz yalnız həmin üslubun taymfreymlərinə görə yoxlanılır:

| Vəziyyət | Nə vaxt |
|---|---|
| **Plan pozulub** (qırmızı) | Bot bu üslub üçün indi əks ideya verir; və ya giriş TF-də bağlanmış şam strukturu əleyhinə qırıb (alışda son dibin altı, satışda son zirvənin üstü); və ya qiymət stopu keçib. |
| **Diqqət** (qızılı) | Üslub qrupunun və ya giriş TF-in balı əleyhinə dönüb, amma əks ideya üçün zəifdir; giriş TF-in bağlanışı Supertrend-in əks tərəfindədir; üslubun trend filtri (varsa) əleyhinədir; qiymət stopa 0.3R-dən yaxındır; yaxın saatlarda yüksək təsirli xəbər var. |
| **Plan qüvvədədir** (yaşıl) | Bunların heç biri yoxdur. |

Üslubdan kiçik taymfreymlərin (məs. Swing üçün M15, H1) dönməsi ayrıca "səs-küy" kimi yazılır: planı dəyişmir. İzləyici analizi nə qədər tez-tez yeniləməyin kifayət olduğunu da deyir: Intraday üçün saatda bir, Swing üçün 4 saatda bir, Mövqe üçün gündə bir. Giriş TF-in şamı son analizdən sonra bağlanıbsa, analizi yeniləməyi təklif edir. Bu, botun qaydalarına görə qiymətləndirmədir; çıxmaq qərarı sizindir.

### Canlı qiymət necə işləyir

Saytda kiçik Vercel funksiyası var (`api/live`). O, Twelve Data-dan son 4 saatın 1 dəqiqəlik şamlarını alır. Açar yalnız serverdə qalır, brauzerə düşmür; yerləşdirmə zamanı GitHub Secrets-dən ötürülür, sizdən əlavə heç nə tələb olunmur.

- Sayt canlı qiyməti yalnız online alət üçün 30 saniyədə bir soruşur (17 dekabr 2026-a qədər 45 saniyə idi; izləmədəki alət üçün 15 dəqiqədə bir, offline alət üçün heç). Cavab Vercel-in CDN-ində 25 saniyə saxlanır: saytı neçə nəfər açsa da, Twelve Data-ya 30 saniyədə təxminən 1 sorğu (1 kredit) gedir.
- Sorğu yalnız sayt ekranda görünəndə gedir: tab arxa plandadırsa, pəncərə kiçildilibsə və ya telefonun ekranı kilidlidirsə, kredit xərclənmir. Sayt ekranda açıq qaldığı hər saat ~120 kredit edir.
- Sayt yalnız ekranda açıq olanda və bazar açıq olanda soruşur. Həftə sonu analiz bazarı bağlı göstərir, canlı sorğu getmir.
- **Limit qoruyucusu:** funksiya 30 dəqiqədən bir günlük istifadəni yoxlayır. Günlük limitdən 150 sorğu qalanda canlı yenilənmə həmin gün dayanır və saytda bu barədə yazılır. Bu ehtiyat düymə ilə başladılan analizlər üçündür (gündə ən çox 25 analiz × 5 sorğu).

### Analiz düyməsi

Qrafikin altında **"Yeni analiz et"** düyməsi var. Basanda saytın kiçik server funksiyası (`api/analyze`) GitHub-da "XAUUSD analiz" işini baxdığınız alət üçün başladır (iş "Analiz xauusd" və ya "Analiz eurusd" adı ilə görünür). İş 2–3 dəqiqə çəkir: yeni qiymətlər alınır, analiz edilir, sayt yenidən yerləşdirilir və açıq səhifə özü yenilənir. Düymənin yanında keçən vaxt və nəticə yazılır.

- **Kod:** düyməni yalnız kodu bilən başlada bilər. İlk dəfə sayt kodu soruşur, düz olanda brauzer onu yadda saxlayır (`localStorage`) və bir daha soruşmur. Kod yanlışdırsa, yadda saxlanmır. Eyni kod "Mənim əməliyyatlarım"ı cihazlar arasında eyniləşdirir. 10 dəqiqədə 20 yanlış kod yazılsa, server kodu 10 dəqiqəlik qəbul etmir (təxminə qarşı); kod nə qədər uzundursa, bir o qədər etibarlıdır.
- **Qoruma:** eyni anda bir analiz gedir; iki analiz arasında ən azı 5 dəqiqə olmalıdır; gündə (UTC) ən çox 25 analiz.
- **Gizlilik:** GitHub tokeni və kod yalnız serverdədir, brauzerə düşmür. Yerləşdirmə zamanı GitHub Secrets-dən ötürülür.
- Analizi GitHub-da **Actions → XAUUSD analiz → Run workflow** ilə də başlatmaq olar: `pair` sahəsində `xauusd` və ya `eurusd` seçin.

**Düyməni qoşmaq (bir dəfə):**

1. **GitHub tokeni:** GitHub → sağ yuxarıda profil şəkli → **Settings → Developer settings → Personal access tokens → Fine-grained tokens → Generate new token**.
   - Token name: `goldbt-dugme`. Expiration: ən uzun müddəti seçin.
   - Repository access: **Only select repositories** → `GoldBT`.
   - Permissions → Repository permissions → **Actions: Read and write**. Başqa icazə lazım deyil.
   - **Generate token**, tokeni dərhal kopyalayın (bir dəfə göstərilir).
2. **Kod:** özünüz bir kod fikirləşin: ən azı 10 simvol, hərf və rəqəm qarışıq. Bunu yalnız siz bilməlisiniz.
3. **GitHub Secrets:** repo → **Settings → Secrets and variables → Actions → New repository secret**:
   - `GH_DISPATCH_TOKEN` — 1-ci addımdakı token;
   - `ANALYZE_CODE` — 2-ci addımdakı kod.
4. **Actions → XAUUSD analiz → Run workflow** bir dəfə əl ilə işə salın ki, token və kod sayta ötürülsün. Bundan sonra düymə işləyir.

Tokenin müddəti bitəndə düymənin yanında "GitHub tokeni işləmir" yazılır: yeni token yaradıb `GH_DISPATCH_TOKEN`-i yeniləyin və 4-cü addımı təkrarlayın.

### Üslubların öz qaydaları və araşdırma

Ümumi qayda: ideya üçün üslub qrupunun balı ən azı ±30, uyğunluğu 60% olmalıdır. Intraday və Swing üçün əlavə filtrlər var (`config.yaml` → `setup.by_horizon`). Onlar keçmiş data araşdırması ilə seçilib:

```bash
python -m goldbt research --cache raw.pkl --out research.md   # və ya Actions → "Qaydaların araşdırması"
```

Araşdırma Twelve Data-dan uzun tarixçə götürür: M15 ~7 ay, H1 ~2 il, D1 ~19 il. Bu, ~10 sorğudur; data 72 saat keşdə saxlanır. Intraday üçün 128, Swing üçün 160 variant canlı botun kodu və jurnalın hesab qaydası ilə yoxlanılır, hər ideyadan 0.40$ spred çıxılır. Variantlar dövrün birinci yarısında seçilir, ikinci yarı yoxlamadır. Nəticə işin xülasəsində cədvəl kimi görünür (yalnız yekun rəqəmlər).

İkinci araşdırma, `--study filters` (Actions-da "study: filters"), sessiya və volatillik filtrlərini yoxlayır:
- **sessiya:** ideyanın yarandığı saat, UTC. Variantlar: hamısı; Asiyasız (07:00–20:59); London+NY (12:00–16:59).
- **volatillik:** giriş TF-in ADX-i (≥20, ≥25) və ATR dərəcəsi (30%-dən yuxarı; 80%-dən aşağı). ATR dərəcəsi: giriş TF-in ATR-i (qiymətə görə %) son 500 şamın neçə faizindən yüksəkdir. Hər analizdə hesablanır (`metrics.atr_rank`).

Hər filtr həm botun hazırkı qaydalarının, həm də ümumi qaydaların üzərində yoxlanılır. Filtr yalnız öz bazasından həm 1-ci, həm 2-ci yarıda yaxşıdırsa faydalı sayılır. Hesabatda bir də sessiyalar üzrə bölgü var: hansı saatda açılan ideya necə nəticə verib. Araşdırma özü canlı botu dəyişmir.

17 dekabr 2026 nəticəsi (xalis R, ideya başına; 1-ci / 2-ci yarı):

| Intraday (6.6 ay) | İdeya | Xalis R | Maks. geriləmə |
|---|---|---|---|
| hazırkı qaydalar (ATR filtrindən əvvəl) | 181 | +0.13 / +0.05 | 16.4R |
| + bazar sakit deyil (ATR > 30%) | 138 | +0.23 / +0.13 | 11.0R |
| + yalnız London+NY saatları | 85 | +0.15 / +0.56 | 5.5R |
| + hər ikisi | 73 | +0.28 / +0.60 | 4.9R |
| + ADX ≥ 20 | 133 | −0.04 / −0.18 | 27.3R |

- **Intraday-ə ATR filtri tətbiq olunub (`min_atr_rank: 0.3`):** hər iki yarıda yaxşılaşdırıb, filtrsiz ümumi qaydalarda da (+0.09 / −0.05 əvəzinə +0.17 / +0.02).
- **London+NY saatları tətbiq olunmayıb:** rəqəmlər daha yaxşıdır, amma ümumi qaydalarda 1-ci yarıda pisləşdirib, sessiyalar üzrə bölgü də iki qayda dəsti arasında ziddiyyətlidir. Birlikdə ayda cəmi ~11 ideya qalır.
- **ADX filtri zərər verir:** güclü trend tələb etmək girişi gecikdirir.
- **Swing dəyişməyib:** heç bir filtr hər iki qayda dəstində ardıcıl yaxşılaşma verməyib.

14 dekabr 2026 araşdırmasının nəticəsi (xalis R, ideya başına; 1-ci yarı / 2-ci yarı):

| Üslub | Əvvəlki qaydalar | Yeni qaydalar | Filtrlər |
|---|---|---|---|
| Swing (21 ay) | +0.26 / −0.07, ayda 12 ideya, maks. geriləmə 22.5R | +0.60 / +0.16, ayda 5 ideya, maks. geriləmə 10.1R | bal ≥45, uyğunluq ≥75%; H4 RSI həddən artıq zonada deyil; stopdan sonra 6 H4 şamı (24 saat) fasilə: ölçüləndə bloklayırdı, indi yalnız xəbərdarlıqdır |
| Intraday (6.7 ay) | +0.10 / −0.18, ayda 65 ideya, maks. geriləmə 43.7R | +0.32 / +0.03, ayda 25 ideya, maks. geriləmə 11.1R | D1 balı ideya istiqamətində (≥15); H1 RSI həddən artıq zonada deyil; stopdan sonra 6 H1 şamı fasilə: ölçüləndə bloklayırdı, indi yalnız xəbərdarlıqdır; 17 dek-dən: bazar sakitdirsə (H1 ATR-i son 500 şamın ən aşağı 30%-ində) ideya yoxdur |

- **Swing:** sərt hədd və fasilə 2-ci yarıda da işləyib: sərt həddli 80 variantdan 69-u hər iki yarıda müsbətdir. Yenə də 2-ci yarıda cəmi 40 ideya var: bu, üstünlüyün sübutu deyil, yalnız ən dayanıqlı seçimdir.
- **Intraday:** heç bir variant 2-ci yarıda etibarlı müsbət olmayıb. Filtr itkini azaldır, amma üstünlük yaratmır. Qısa müddətli əməliyyat üçün Swing və Mövqe ideyalarına üstünlük verin.
- Mövqe (D1) qaydaları dəyişməyib: həftəlik yoxlamada 12 ildə ideya başına +0.22R.
- **Intraday-də sakit bazar filtri (17 dek 2026-dan, `min_atr_rank: 0.3`):** H1-in ATR-i son 500 şamın ən aşağı 30%-indədirsə Intraday ideyası verilmir. Saytda İdeyalar bölməsində "Intraday: bazar sakitdir …, yeni ideya verilmir" yazılır. Intraday kartının yoxlama siyahısında "Bazar sakit deyil" maddəsi olur. Səbəb yuxarıdakı filtr araşdırmasıdır: bu ideyalar keçmiş datada ümumilikdə zərər verib.
- **Stopdan sonrakı fasilə xəbərdarlıqdır, ideyanı gizlətmir (17 dek 2026-dan, `setup.cooldown_mode: warn`):** ideya stopla bağlananda həmin üslub və istiqamət üçün 6 şamlıq fasilə başlayır (Intraday 6 saat, Swing 24 saat). Bu vaxt yeni ideya yenə göstərilir, amma kartda **"Xəbərdarlıq: stopdan sonrakı fasilə"** yazılır, fasilənin bitmə vaxtı ilə; yoxlama siyahısında "Stopdan sonrakı fasilədədir" ödənməyən şərt kimi çıxır, qrafikin altındakı siyahıda isə "stopdan sonra" işarəsi olur. Səbəb: araşdırmada fasilə Swing-də ən faydalı filtr idi (bloklayanda fasiləli variantların 61/80-i hər iki yarıda müsbət olub, fasiləsizlərin 32/80-i; orta xalis R +0.39 / +0.06 əvəzinə +0.26 / −0.01), Intraday-də təsiri kiçik idi. Keçmiş data yoxlaması fasilədə verilən ideyaların nəticəsini ayrıca göstərir və kartdakı xəbərdarlıq bu rəqəmləri yazır. Əvvəlki kimi gizlətmək üçün `config.yaml`-da `cooldown_mode: block` yazın; onda saytda "… ideyası fasilədədir" yazılır.

#### EUR/USD araşdırması (17 dekabr 2026)

Eyni araşdırma EUR/USD üçün ayrıca işlədilib: `python -m goldbt research --pair eurusd` (Actions-da `pair: eurusd`). Hər ideyadan 1.2 pip xərc çıxılır. Stopdan sonrakı fasilə xəbərdarlıq olduğu üçün (ideyanı gizlətmir) fasiləli variantlar yoxlanmayıb, onların yerinə ATR filtri (bazar sakit deyil) yoxlanılıb. Xalis R ideya başına, 1-ci / 2-ci yarı:

| Üslub | Qızılın qaydaları ilə | EUR/USD-nin öz qaydaları | Qaydalar |
|---|---|---|---|
| Swing (22.6 ay) | −0.11 / +0.08, ayda 5 ideya, maks. geriləmə 26.8R | +0.15 / +0.31, ayda 3 ideya, maks. geriləmə 6.9R | bal ≥45, uyğunluq ≥75%; W1 balı ideya istiqamətində (≥15); H4 RSI həddən artıq zonada deyil; bazar sakit deyil (H4 ATR-i son 500 şamın ən aşağı 30%-ində deyil) |
| Intraday (6.5 ay) | −0.32 / +0.28, ayda 21 ideya, maks. geriləmə 22.3R | −0.01 / +0.20, ayda 33 ideya, maks. geriləmə 11.3R | qiymət D1 EMA50-nin ideya tərəfində; bazar sakit deyil (H1 ATR-i son 500 şamın ən aşağı 30%-ində deyil); TP1 1R, TP2 2R (qızılda 1.5R / 3R) |

- **Swing:** seçilmiş qaydalar hər iki yarıda müsbətdir. RSI və ATR filtrləri ən ardıcıl amillərdir: hər birinin olduğu 80 variantdan 20-si hər iki yarıda müsbətdir, olmayanlardan heç biri. 2-ci yarıda ən yaxşı trend filtri W1 balı olub. Yenə də 1-ci yarıda cəmi 26 ideya var: bu, üstünlüyün sübutu deyil, ən dayanıqlı seçimdir.
- **Intraday:** 128 variantdan heç biri hər iki yarıda müsbət olmayıb. Seçilmiş qaydalar 1-ci yarıda zərərsizdir (qızılın qaydaları −0.32 idi), maks. geriləmə iki dəfə azalıb. 2-ci yarıda qızılın qaydaları bir az yaxşı olub (+0.28 / +0.20). Kiçik hədəflər (1R / 2R) 1-ci yarıda kömək edib, 2-ci yarıda orta hesabla zəiflədib: bu seçim bazar rejimindən asılıdır. EUR/USD-də də qısa müddətli əməliyyat üçün Swing və Mövqe ideyalarına üstünlük verin.
- **Filtrlər yeni qaydalarla yenidən yoxlanılıb, heç biri tətbiq olunmayıb.** Intraday-də Asiya saatlarında (UTC 21:00–06:59) açılan ideyalar hər iki yarıda zərərli olub (39 ideya, −0.22 / −0.01), London saatlarındakılar (07:00–11:59) ən yaxşı olub (+0.11 / +0.39). Amma Asiya saatlarını çıxarmaq 1-ci yarını demək olar dəyişmir (−0.01), ona görə filtr qoyulmayıb: Asiya saatlarındakı Intraday ideyasına ehtiyatla yanaşın. London+NY saatları (12:00–16:59) hər iki üslubda cəmi nəticəni pisləşdirib, ADX filtrinin təsiri isə yarılar arasında ziddiyyətlidir.
- Stopdan sonrakı fasilə qızıldakı kimidir: 6 şam, yalnız xəbərdarlıq. Mövqe (D1) qaydaları dəyişməyib.

### İdeya jurnalı və hesab qaydası

Bot verdiyi hər ideyanı daxildə qeyd edir və sonrakı şamlarla nəticəsini izləyir. Saytda ayrıca bölmə kimi göstərilmir: lazım olduğu yer stopdan sonrakı fasilədir (ideya stopla bağlananda həmin üslub və istiqamət `cooldown_bars` qədər şam fasiləyə çıxır; `cooldown_mode: warn` olanda bu vaxt verilən ideya xəbərdarlıqla göstərilir və jurnalda `warned` kimi qeyd olunur). Keçmiş data yoxlaması da nəticəni eyni qaydayla hesablayır:

- Giriş ideyanın verildiyi andakı qiymətdir; səviyyələr ideya ilk göründüyü andakı kimi saxlanır.
- TP1-dən əvvəl stop: −1R (R, giriş ilə stop arasındakı məsafədir).
- TP1 alınanda yarısı bağlanır, stop girişə çəkilir; qalan yarısı TP2-də (+3R) və ya girişdə bağlanır.
- Eyni şamda həm stop, həm TP1 olarsa stop sayılır.
- Hər üslubun ən uzun gözləmə müddəti var (`journal.max_hours`): Scalping 24 saat, Intraday 3 gün, Swing 10 gün, Mövqe 40 gün. Sonra açıq hissə o andakı qiymətlə bağlanır.
- İdeya TP1, TP2, stopa çatanda və ya vaxtı bitəndə Telegram-a qısa bildiriş gəlir (`alerts.on_idea_result`).

## Telegram-a nə vaxt yazır

`config.yaml` → `telegram.mode`:

- `alerts` (standart): hər analizdən sonra **qısa bildiriş** və sayta link. Dəyişiklik varsa, bildirişdə yazılır:
  - ümumi bias dəyişəndə (məs. Neytral → Alış);
  - yeni ticarət ideyası yarananda;
  - jurnaldakı ideya TP1, TP2, stopa çatanda və ya vaxtı bitəndə.
- `full`: hər analizdən sonra qrafikli tam hesabat gəlir.
- `off`: Telegram-a heç nə getmir, yalnız sayt.

Analiz yalnız düymə ilə və ya GitHub-da **Actions → XAUUSD analiz → Run workflow** ilə başlayır, ona görə bildiriş də yalnız onda gəlir.

Bazar bağlı olanda (həftəsonu) sayt son analizi "Bazar bağlıdır" qeydi ilə göstərir.

## Quraşdırma (təxminən 10 dəqiqə, hamısı brauzerdə)

1. **Twelve Data açarı:** [twelvedata.com](https://twelvedata.com) saytında pulsuz qeydiyyatdan keçin. Açar "API Keys" bölməsindədir.
2. **Telegram botu:**
   - Telegram-da `@BotFather`-ə `/newbot` yazın, ad verin və **token**-i götürün.
   - Yeni botunuza `/start` yazın.
   - Brauzerdə `https://api.telegram.org/bot<TOKEN>/getUpdates` ünvanını açın və `"chat":{"id": ...}` rəqəmini götürün. Bu, **chat ID**-dir. Alternativ olaraq `@userinfobot` sizin ID-nizi göstərir.
   - Kanal və ya qrupa göndərmək üçün botu ora admin kimi əlavə edin və həmin söhbətin ID-sini götürün.
3. **Claude API açarı (istəyə bağlı, AI şərhi üçün):** [Claude Console](https://console.anthropic.com) → API Keys. Açar yoxdursa, saytda "Claude şərhi" bölməsi göstərilmir.
4. **Vercel tokeni (sayt üçün):** [vercel.com/account/settings/tokens](https://vercel.com/account/settings/tokens) → **Create Token**.
   - Ad: `goldbt-github`. Scope: komandanız (**Ali's projects**). Müddət: istədiyiniz kimi (məs. 1 il).
   - Token yalnız bir dəfə göstərilir, dərhal kopyalayın.
5. **GitHub Secrets:** repo → **Settings → Secrets and variables → Actions → New repository secret**. Bu adlarla əlavə edin:
   - `TWELVEDATA_API_KEY`
   - `VERCEL_TOKEN`
   - `TELEGRAM_BOT_TOKEN` və `TELEGRAM_CHAT_ID` (istəyə bağlı, bildirişlər üçün)
   - `ANTHROPIC_API_KEY` (istəyə bağlı)
   - `GH_DISPATCH_TOKEN` və `ANALYZE_CODE` (saytdakı analiz düyməsi üçün, yuxarıda: "Analiz düyməsi")
6. **Sınaq:** **Actions → XAUUSD analiz → Run workflow** (mode: `full`). 2–3 dəqiqəyə sayt açılmalı, Telegram-a qısa xülasə gəlməlidir. Xəta olarsa, həmin işin logunda və "Summary" bölməsində görünəcək.

Telegram secret-ləri yoxdursa, bot Telegram-ı atlayır, sayt yenə yenilənir. `VERCEL_TOKEN` yoxdursa, sayt yerləşdirilmir.

`GH_DISPATCH_TOKEN` və ya `ANALYZE_CODE` yoxdursa, saytdakı düymə bağlı qalır və yanında "Düymə hələ qoşulmayıb" yazılır.

## Limitlər və xərc

- **Twelve Data pulsuz plan:** dəqiqədə 8, gündə 800 sorğu. Hər analiz 5 sorğu edir (gündə ən çox 25 analiz, yəni 125 sorğu). Keçmiş data yoxlaması həftədə 3 sorğu edir. Canlı qiymət sayt ekranda açıq olduğu hər 30 saniyədə 1 sorğu edir (saatda ~120); bu, gündə təxminən 5–5.5 saat canlı izləməyə çatır (həmin gün edilən analizlər də bu limitdən gedir), sonra limit qoruyucusu canlı yenilənməni dayandırır. 45 saniyədə bir olanda 7.5–8 saat çatırdı: geri qaytarmaq üçün `app.js`-də `LIVE_MS`-i 45, `api/live.js`-də `FRESH_S`-i 40 edin.
- **Vercel Hobby:** pulsuzdur. Hər analiz saytı bir dəfə yerləşdirir, gündə ən çox 25 dəfə (limit 100).
- **GitHub Actions:** açıq (public) repoda pulsuzdur.
- **Claude API:** açar varsa, hər analiz bir şərh yazır, təxminən $0.05–0.10 (model `claude-opus-5-5`). Ucuzlaşdırmaq üçün `config.yaml`-da `ai.model`-i `claude-sonnet-5-5` və ya `claude-haiku-5-5` edin.
- Kodlar açıq repoda görünür. Açarlar isə yalnız GitHub Secrets-də saxlanır və heç yerdə görünmür.

## Tənzimləmə: `config.yaml` (qızıl) və `config.eurusd.yaml` (EUR/USD)

Hər faylın `instrument` bölməsi alətin özüdür: rəqəm sayı, lot ölçüsü, mümkün qiymət aralığı, xəbər təqviminin ölkələri, xəbər axtarışı və TradingView simvolu. Qalan bölmələr hər alət üçün ayrıdır:

- `timeframes`: taymfreymlər və onların ümumi baldakı çəkisi.
- `horizons`: ticarət üslubları və ideyanın hansı TF-də qurulacağı.
- `blend`: texniki və fundamental balın payı.
- `setup`: ideya üçün minimum bal/uyğunluq, SL üçün ATR hədləri, TP üçün R nisbətləri.
- `alerts`: bildiriş qaydaları (bias dəyişikliyi, yeni ideya, ideyanın nəticəsi).
- `telegram.mode`: `alerts`, `full` və ya `off`.
- `site`: saytın ünvanı (bildirişdəki link) və tarixçənin uzunluğu.
- `ai`: model, `effort`, şərhin açıq/bağlı olması.
- `journal.max_hours`: ideya nəticəsinin ən uzun gözləmə müddəti, üslub üzrə.

## Claude Code sessiyasında istifadə

```bash
python -m goldbt analyze --mode print            # canlı analiz, ekrana çap (Telegram-a getmir)
python -m goldbt analyze --mode print --pair eurusd   # EUR/USD (standart: xauusd); backtest və research də --pair qəbul edir
python -m goldbt analyze --mode print --offline  # sintetik data ilə şəbəkəsiz sınaq
python -m goldbt backtest --max-age-days 0 --out bt.json   # keçmiş data yoxlaması (3 sorğu, 3–5 dəqiqə)
python -m goldbt research --cache raw.pkl --out r.md       # üslub qaydalarının araşdırması (~10 sorğu, ~7 dəqiqə)
python -m goldbt research --study filters --cache raw.pkl  # sessiya və volatillik filtrləri (eyni data)
python -m http.server -d out/site 8000           # qurulmuş saytı lokal açmaq
python -m pytest -q                              # testlər
node --test tests/js/*.test.mjs                  # saytın server funksiyalarının testləri
```

## Problemlər və həlli

| Əlamət | Səbəb / həll |
|---|---|
| Logda `Twelve Data ... 401 apikey parameter is incorrect` | `TWELVEDATA_API_KEY` səhvdir. Yalnız açarın özünü yapışdırın, boşluq və "apikey" sözü olmadan. |
| `sendMessage: 400 chat not found` | Bota əvvəlcə `/start` yazın. Kanal üçün botu admin edin, ID `-100...` ilə başlamalıdır. |
| `sendMessage: 401 Unauthorized` | `TELEGRAM_BOT_TOKEN` səhvdir. BotFather-dən yenidən götürün. |
| Saytda "Claude şərhi" bölməsi görünmür | Bu normaldır: bölmə yalnız şərh olanda görünür. Açar əlavə etmisinizsə, `ANTHROPIC_API_KEY` etibarsız ola bilər; logda səbəb yazılır. |
| "Saytı Vercel-ə yerləşdir" addımı atlanıb (skipped) | `VERCEL_TOKEN` secret-i yoxdur. |
| Vercel addımında `The specified token is not valid` | Token səhvdir və ya müddəti bitib. Vercel-də yenisini yaradıb secret-i yeniləyin. |
| Sayt Vercel giriş səhifəsi göstərir | `goldbt.vercel.app` ünvanını açın. `goldbt-xxxx.vercel.app` kimi ayrıca yerləşdirmə linkləri qorunur, əsas ünvan açıqdır. |
| Saytda "Canlı qiymət müvəqqəti alınmadı" | Twelve Data dəqiqəlik limiti və ya qısa fasilə; sayt bir az sonra özü yenidən yoxlayır. |
| Saytda "Canlı yenilənmə bu gün üçün dayandırılıb" | Günlük 800 sorğunun son 150-si analizlərə saxlanılır. Növbəti UTC günü canlı yenilənmə özü bərpa olunur. |
| Düymənin yanında "Düymə hələ qoşulmayıb" | `GH_DISPATCH_TOKEN` və `ANALYZE_CODE` secret-ləri yoxdur və ya əlavə olunandan sonra analiz bir dəfə də işləməyib. "Analiz düyməsi" bölməsinə baxın. |
| "…icazəsi yoxdur (403)" | Tokenə Actions icazəsi verilməyib. GitHub → Settings → Developer settings → Fine-grained tokens → tokeni açın → Edit → Repository permissions → **Actions: Read and write** → Update. Mövcud tokenin icazəsini dəyişmək kifayətdir, secret-i yeniləmək lazım deyil. |
| "…repozitoriyasını görmür (404)" | Tokenin Repository access hissəsində GoldBT seçilməyib (məsələn, "Public repositories" seçilib). Edit → **Only select repositories** → GoldBT → Update. |
| "…etibarsızdır və ya müddəti bitib (401)" | Token silinib və ya müddəti bitib. Yeni token yaradıb `GH_DISPATCH_TOKEN`-i yeniləyin, sonra Run workflow. |
| "Kod yanlışdır" | `ANALYZE_CODE` secret-indəki kodu yazın. Secret-i dəyişmisinizsə, Run workflow ilə saytı yeniləyin. |
| "Mənim əməliyyatlarım"da "Serverə qoşulmaq alınmadı: …" | Səbəb iki nöqtədən sonra yazılır: "internet bağlantısı yoxdur", "server vaxtında cavab vermədi" (telefonda bir anlıq əlaqə itkisi), "serverin yaddaşı cavab vermədi" və s. Sayt özü yenidən cəhd edir (3 s, 10 s, 30 s, 1 dəq, 2 dəq), internet qayıdanda dərhal göndərir; xəta yalnız ardıcıl iki cəhd alınmayanda görünür. Dəyişikliklər cihazda saxlanıb. Uzun müddət qalırsa, Vercel → goldbt → Logs-da `api/sync` sətirlərinə baxın (loglar 1 saat saxlanır). |
| "Cihazlar arası eyniləşdirmə serverdə hələ qurulmayıb" | Vercel-də layihəyə Blob yaddaşı qoşulmayıb (`BLOB_READ_WRITE_TOKEN` yoxdur) və ya `ANALYZE_CODE` yoxdur. Vercel → goldbt → Storage → Blob (Private) yaradıb layihəyə qoşun, sonra Run workflow. |
| "Çox sayda yanlış kod yazılıb" | Son 10 dəqiqədə çox yanlış kod yazılıb. 10 dəqiqə gözləyib düz kodu yazın. |
| "Analiz xəta ilə bitdi" | GitHub → Actions → son "XAUUSD analiz" işinin logunda səbəb yazılır. |
| Fundamental bölmədə "... alınmadı" | Mənbə müvəqqəti cavab vermir; bir az sonra analizi yeniləyin. |
| EUR/USD fundamental bölməsində "ECB: avrozonanın 2 illik gəlirliyi alınmadı" | ECB-nin data API-si (`data-api.ecb.europa.eu`) cavab vermədi. Bal bu dəfə yalnız COT-dan hesablanıb; növbəti analizdə özü bərpa olunur. |
| Xəbərlərin altında "Təqvim mənbəsi bu dəfə cavab vermədi; ... nüsxə göstərilir" | ForexFactory təqvimi sorğuya cavab vermədi (adətən 429, çox sorğu). Bu həftənin son alınmış nüsxəsi göstərilir; cədvəl düzgündür, yalnız yeni çıxmış faktiki rəqəmlər olmaya bilər. Bot təqvimi 50 dəqiqədə ən çox bir dəfə soruşur. |
| Saytda "… datası yoxlamadan keçmədi" | Gələn fayl başqa alətə aiddir və ya qiyməti alətin aralığından kənardadır. Sayt onu göstərmir. Bir neçə dəqiqə sonra səhifəni yeniləyin; təkrarlansa, həmin alət üçün analizi yenidən başladın. |
| Saytda "EUR/USD üçün hələ analiz yoxdur" | Bu alət hələ bir dəfə də analiz olunmayıb. Aləti online edin, sonra "Yeni analiz et" düyməsini basın. |
| İdeyalar bölməsi boşdur: "İdeyalar yalnız online alət üçün göstərilir" | Baxdığınız alət offline və ya izləmədədir. Yuxarıdakı zolaqda "Online et" düyməsini basın. |
| "Yeni analiz et" düyməsi bağlıdır: "… offline-dır" | Offline alət analiz olunmur. Əvvəlcə onu online edin. |
| Analiz xəta ilə bitdi, logda "Digər alətin datası canlı saytdan alınmadı" | Sayt yerləşdirilmədi ki, digər alətin datası itməsin; köhnə versiya qalır. Bir az sonra analizi yenidən başladın. |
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
  site/          build.py (data/<alət>/*.json), pairs.py (alətlər siyahısı, digər alətin datasının köçürülməsi), static/ (index.html, style.css, app.js, api/live.js, api/analyze.js, api/sync.js, qrafik kitabxanası)
  journal.py     ideya jurnalı (nəticənin izlənməsi)
  backtest.py    keçmiş data yoxlaması
  research.py    üslub qaydalarının, sessiya və volatillik filtrlərinin araşdırması
  analysis.py, state.py (state/<alət>.json), instrument.py (alətin rəqəm sayı və s.), cli.py
config.yaml, config.eurusd.yaml   hər alətin ayarları
.github/workflows/analyze.yml   əl ilə / düymə ilə: həftəlik yoxlama, analiz, Vercel-ə yerləşdirmə
.github/workflows/research.yml  əl ilə: üslub qaydalarının və ya filtrlərin araşdırması (sayta toxunmur)
.github/workflows/ci.yml        testlər
```

> ⚠️ Bu bot maliyyə məsləhəti vermir. İndikatorlar keçmiş qiymətə əsaslanır və gələcəyi zəmanət etmir. Ticarət qərarı və risk sizindir.
