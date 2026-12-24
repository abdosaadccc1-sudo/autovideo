# autovideo.analytics

يجمع أداء فيديوهات يوتيوب في `analytics.json` في جذر المشروع، مستقلًا عن
`history.json`، حتى يقرأه الخط لاحقًا.

```bash
python -m autovideo.analytics [--window-days 28] [--require-analytics]
```

## المصادر الثلاثة (حالة كل مصدر معلنة في الخرج)

| المصدر | البيانات | الحالة الحالية |
|---|---|---|
| A: YouTube Data API v3 `videos.list` | views/likes/comments/title/published/privacy/duration/thumbnail URLs | يعمل بالتوكن الحالي `yt_refresh_token` إن قبله الـAPI؛ يتحقق ولا يفترض |
| B: YouTube Analytics API v2 `reports` (`dimensions=video`) | views, estimatedMinutesWatched, averageViewDuration, averageViewPercentage, subscribersGained | يحتاج scope `yt-analytics.readonly` غير الموجود في الموافقة الحالية؛ يحتاج توكن منفصل `yt_analytics_refresh_token` |
| C: impressions / CTR | نسبة النقر | ليست في `reports.query`؛ تحتاج Reporting API (reach CSV) أو إدخالًا يدويًا في `analytics_reach.json` بشكل `{"<video_id>": {"impressions": 1234, "ctr": 4.5}}`. من غيرهما تظهر `not_configured` والقيم `null` — لا تُختلق ولا تُصفَّر |

غياب أي قيمة = `null` + حالة/تحذير، أبدًا ليس صفرًا. فيديو محذوف أو
`viewCount` غائب يبقيان `null` ويُذكران في `warnings`.

## الخرج

`analytics.json` (`schema_version: 1`): `generated_at`، `window`،
`sources` بحالة كل مصدر وخطئه، `videos` مفتاحها `video_id` وفيها
title/topic/published_at/thumb_text/thumbnail_identity/privacy/is_public/
age_hours/views_per_day و`public`/`watch`/`reach`/`data_quality`، ثم
`rankings` و`warnings`. الكتابة ذرية (tmp + fsync + replace). الدمج مع
لقطة سابقة يحافظ على آخر قيمة جيدة ويعلمها `stale` بدل مسحها؛ ولو فشلت
كل المصادر ووجدت لقطة جيدة سابقة لا يُكتب فوقها ويخرج البرنامج غير صفري.

`thumbnail_identity`: `thumb_text` لو النص موجود في التاريخ، و`url_only`
(ثقة منخفضة) لو لم يبقَ غير روابط الصورة — كما في نسخة الريبو المقلّمة —
و`unknown` غير ذلك.

## الترتيب

محافظ: `views_per_day` مطبّع بالعمر، حد أدنى 48 ساعة للحكم، وسيط
للمجموعات (topic / thumb_text / title_variant / thumb_variant)، وحكم
`insufficient_data` لو المجموعة المؤهلة أقل من 3. لا تبديل تلقائي لعنوان
أو صورة مصغرة؛ الناتج دليل ملاحظة لقرار صاحب القناة.

## أكواد الخروج

- `0` نجاح، ولو جزئيًا مصرّحًا به في `sources`.
- `2` scope التحليلات ناقص مع `--require-analytics`.
- `3` فشل كل المصادر.
- `4` مدخلات محلية تالفة (history/config/لقطة سابقة).

## مفاتيح config (أسماء فقط؛ القيم لا تُطبع أبدًا)

`yt_client_id`، `yt_client_secret`، `yt_refresh_token` للمصدر A،
و`yt_analytics_refresh_token` للمصدر B بعد موافقة OAuth تشمل
`yt-analytics.readonly` وتفعيل YouTube Analytics API للمشروع.

