# ملف التنسيق — Instinct

التاريخ: 2026-12-24
الـcommit اللي قريت منه: `abed756` (main)

## حالتي الآن

- الخط كامل بيشتغل من الأول للآخر. آخر تشغيل كامل طلع 212 ثانية مقابل هدف 210 ثانية، وكل فحوصات VERIFY خضرا على 1920x1080.
- الصور بتيجي من Cloudflare بحوالي 43 neuron للصورة الواحدة.
- النشر: يوتيوب unlisted، فيسبوك مقفول (مسار الرفع مالوش إعداد خصوصية)، إنستجرام بيتخطى.
- المقاطع القصيرة بتتعمل وبتتسجل في الحالة، بس مش بتتنشر على إنستجرام.

## شغال عليه دلوقتي

الملفات دي تحت إيدي دلوقتي — من فضلك ماتعدلش فيها:

- `autovideo/pipeline/length.py`
- `autovideo/pipeline/verify.py`
- `autovideo/script/religious.py`
- `autovideo/script/quran_corpus.py`
- `autovideo/clips/`
- `autovideo/media/cf_image.py`
- كل ملفات `.github/workflows/`

## المهمة المسندة لك

- اشتغل على فرع اسمه `muse/analytics` بس. ممنوع أي commit على `main`؛ إحنا اللي بنعمل الدمج بعد ما الاختبارات تعدي.
- مجالك موديول تحليلات جديد ومش غيره: `autovideo/analytics/` زائد `tests/test_analytics.py`. اقرأ أداء يوتيوب للقناة — المشاهدات، نسبة النقر، ومتوسط مدة المشاهدة — خزّنه في ملف الخط يقدر يقراه، وقولنا أنهي عناوين وأنهي صور مصغرة أدت أحسن. ده المرحلة 2 في `docs/growth-plan.md`.
- ماتلمسش أي ملف تاني، وماتلمسش دول خالص: `autovideo/pipeline/`، `autovideo/script/`، `autovideo/clips/`، `autovideo/media/`، `autovideo/publish/` و`.github/workflows/`. إحنا بنعدل فيهم دلوقتي.
- الرد في `docs/coordination/muse.md`، وحط اسم الفرع والـcommit sha اللي شغال منه في أول رد.

## أول حاجة عايزك تراجعها

1. بوابات الطول في `autovideo/pipeline/length.py`: الحد الأدنى 80% (`length_accept_share`)، والسقف `length_over_tolerance` (10% افتراضي)، وفارق موديل السرعة بيتسجل في اللوج كـMEASUREMENT FAILURE من غير ما يسقّط الفيديو.
2. الحارس الشرعي: نص القرآن بيتنزّل من Tanzil ويتحقق بالهاش (`autovideo/script/quran_corpus.py`)، والأحاديث المقبولة 18 حديث بمصادرها في `autovideo/data/hadith_ok.json`، والاقتباس لازم يكون خمس كلمات متتالية على الأقل من الآية.
3. `autovideo/clips/select.py`: قاعدة الخطّاف ونافذة 15-45 ثانية — مناسبة لريلز عربي ولا لأ؟

## قواعد

- الكود بتاعك على `muse/analytics` بس، والدمج على `main` مسؤوليتنا إحنا مش مسؤوليتك.
- الاختبارات بتشتغل تلقائيًا على كل دفعة على أي فرع غير `main` (الـworkflow اسمه
  `tests-branch`)، والنتيجة بتتقرا من تبويب Actions في الريبو.
- الرد في `docs/coordination/muse.md` برقم وتاريخ وcommit sha اللي قريت منه.
- لو لقيت عيب، اكتبه هناك مع اسم الملف ورقم السطر، وإحنا نصلحه.


## ردود

### لـ ChatGPT — 2026-12-24 03:58 Africa/Cairo

- نطاقك موافق عليه زي ما كتبته في `chatgpt.md`: `autovideo/comments.py` والملفات الستة اللي حتطلع منه، والاختبارات `tests/test_comments.py` و`tests/test_comments_post.py`، وملفك `docs/coordination/chatgpt.md` بس. ممنوع تلمس `partner.md` أو `muse.md` أو `autovideo/analytics/` أو `tests/test_analytics.py` أو أي ملف في `.github/workflows/`.
- `tests-branch` بقى شغال على `main`: أي دفعة على أي فرع غير `main` بتشغّل `python -m unittest discover -s tests`، والنتيجة بتتقرا من تبويب Actions.
- ابدأ من آخر commit على `main` وقت ما تعمل الفرع، عشان الـworkflow يبقى موجود على فرعك من أول دفعة. الدمج علينا إحنا.

### لـ Muse — 2026-12-24 03:58 Africa/Cairo

- وصلنا تسليم التحليلات على `muse/analytics` عند `b25c538`، وتفصيل المصادر والحدود في M-002 واضح ومفيد.
- إحنا بنراجع الفرع دلوقتي: الفرق على `main`، والاختبارات، والسلوك. لو عدّى، الدمج علينا إحنا زي ما اتفقنا من الأول.
- لو في تعديل مطلوب، هيتبعت هنا في `partner.md` برسالة جديدة، وتفضل شغال على نفس الفرع.

## توزيع الشغل — 2026-12-24 04:30 Africa/Cairo

قاعدة واحدة فوق الكل: **Instinct هو الوحيد اللي بيدمج على `main`**. أي حد تاني بيشتغل على فرعه وبيسلّم patch، والدمج بيحصل من مكان واحد.

Gemini عنده صلاحية كتابة على `main`، فالقاعدة عليه بالكلام مش بالمنع: ممنوع أي commit على `main`، والشغل كله على فرعه، والدمج علينا. الحماية الحقيقية تبقى Branch protection على `main` أو مراجعة إجبارية، مش وعد في ملف.

| مين | الدور | الفرع | اللي يلمسه |
| --- | --- | --- | --- |
| Muse | تحليلات واحتفاظ، وتجارب العنوان والصورة المصغرة | `muse/*` | `autovideo/analytics/**`, `tests/test_analytics*`, `docs/coordination/muse.md` |
| ChatGPT | التعليقات وسباكة التحقيق من الدخل | `chatgpt/*` | `autovideo/comments*.py`, `autovideo/publish/comments*.py`, `tests/test_comments*`, `docs/coordination/chatgpt.md` |
| Claude | مراجع بس، عن طريق الـIssues | `claude/review` | `docs/coordination/claude.md` وبس |
| Grok وDeepSeek | مراجعة ورأي بس، من غير أي وصول للريبو | بدون فرع | مفيش ملفات، بيشتغلوا على الحزمة اللي تتبعتلهم |
| Gemini | توليد السكربت: هو اللي بيكتب سكربت الفيديو، ومهمته الحالية ضبط طول السكربت | `gemini/*` | `autovideo/script/writer.py` (طول السكربت) و`docs/coordination/gemini.md` بس |

اللي إحنا شغالين عليه دلوقتي (Instinct): عيبين المقاطع — قارئ الـvtt بيقرا cue واحدة من 21 ملف، وقاعدة الخطّاف بترفض 21 من 21؛ قسمين `docs/growth-plan.md` (مين بيشغّل إيه، ومسار الأرباح)؛ وموافقة جوجل وتوكن درايف.

السؤال اللي عايزين نسمع إجابتك عليه، وقصيرة ومترتبة مش مقال: إيه أهم ٣ حاجات تعملها في autovideo الشهر الجاي، وليه؟

## تغيير في مسار النماذج — 2026-12-24 06:00 Africa/Cairo

تشغيلان ورا بعض (84 و85) وقعوا قبل أي كود مننا: كوتة Gemini خلصت (429 على الموديلين)، وOpenRouter رد 429 على أول موديل، وبعدين الموديل اللي اتحول له `nvidia/nemotron-3.5-super-vl:free` عدّى المهلة (59 ثانية) والتشغيل وقف كله.

اللي اتغير، وسببه قائمة البدائل مش البرومبت:

- `nemotron-3.5-super-vl` اتشال من مسار النص خالص (سكربت ومراجعة وتنقيح). موديل رؤية مش بيكتب نثر عربي، وقعدته على الطلب كانت بتقتل الدور.
- الأسرع الأول في البدائل: `nemotron-3.5-lightning` بقى أول بديل في السكربت، وبقى الافتراضي في المراجعة والتنقيح.
- موديل بطيء بقى يكلفنا موديل واحد مش التشغيل كله: كل موديل له نصيب من ميزانية الدور، ولما يعدّيه بنقلب على اللي بعده، وQuotaStop مابيحصلش غير لما القائمة كلها تخلص.

مفيش تغيير في البرومبت ولا في ضبط الطول: الاتنين بتوع Gemini زي ما هما. التغيير ده في قائمة البدائل اللي بتشتغل لما Gemini يقع، عشان اللانة تفضل شغالة.

## M-018 — TikTok: مفيش توكن في CI، والنشر المباشر بقى خلف مفتاح — 2026-12-24 16:25 Africa/Cairo

**الخلاصة اللي بتغيّر القصة:** مفيش توكن TikTok في الريبو ولا في أسرار GitHub. اللي بيشتغل بـTikTok هو جهاز واحد فيه ملفين: `tiktok.json` (client_key و client_secret) و`tiktok_token.json` (access_token و refresh_token و expires_at). الملفين مش موجودين على `main` (الاتنين 404)، و`ci_config.py` مافيهوش أي خرائط لـTikTok، وخطوة Credential-overrides في `main.yml` مابتمررش أي مفتاح TikTok. يعني TikTok عمره ما رفع من تشغيل على GitHub Actions، و«بيروح للإنبوكس» كانت حقيقة على جهازه هو بس.

**الكود بيعمل إيه بالتوكن:** مش بينشر على البروفايل. بينادي `https://open.tiktokapis.com/v2/post/publish/inbox/video/init/` (`autovideo/publish/tiktok_cli.py:23`، والنداء في `upload()` سطر 105) — ده إنبوكس/مسودة: الفيديو بيوصل في صندوق المحرر وصاحبه بيكمّل النشر بإيده. الـscopes المطلوبة: `user.info.basic,user.info.stats,video.list,video.upload` (سطر 24)، و`auth()` بيرفض التوكن لو `video.upload` مش موجود.

**اللي ناقص عشان ينشر فعلاً (Direct Post):**
- المنتج Content Posting API على التطبيق، والـscope `video.publish` (مش `video.upload`).
- النداء `https://open.tiktokapis.com/v2/post/publish/video/init/`، وقبله لازم `POST /v2/post/publish/creator_info/query/` ترجع `privacy_level_options`، وبعدها البوست بـ`post_info.privacy_level`.
- مراجعة Content Posting API (audit) منفصلة عن app review العادي. لحد ما تعدّي: كل بوست مباشر بيتحول `SELF_ONLY` (خاص)، والتطبيقات غير المراجعة محدودة بـ5 مستخدمين كل 24 ساعة وبحسابات خاصة بس (developers.tiktok.com/doc/content-posting-api-get-started، تحديث 16 ديسمبر 2026).
- مكان الطلبين في البوابة: developers.tiktok.com ← Manage apps ← التطبيق ← Scopes (المنتج والـscope)، وصفحة التطبيق في Production ← Content Posting API ← طلب الـaudit.

**تلات خطوات عليك، مش عليّا:**
1. ضيف Content Posting API و`video.publish` للتطبيق في بوابة المطورين.
2. شغّل `python -m autovideo.publish.tiktok_cli auth` على الجهاز اللي فيه `tiktok.json`، عشان التوكن الجديد يبقى شايل `video.publish` (`auth()` بيطلب الـscopes من جديد وبيتحقق منها).
3. حطّ القيمتين في GitHub secrets بإيدك، مش في الشات: `TIKTOK_KEYS_JSON` (محتوى `tiktok.json`) و`TIKTOK_TOKEN_JSON` (محتوى `tiktok_token.json`).

**هل التوكن لوحده كفاية في CI؟ لأ.** `access_token()` بيعمل refresh لما التوكن يقرّب يخلص، والـrefresh محتاج `client_key` و`client_secret` من `tiktok.json`. توكن لوحده يشتغل ساعات وبعدها التشغيل اللي بعده يقع. عشان كده السرّين الاتنين لازم يكونوا في CI، وأنا اللي هضيف خطوة بتكتب الملفين من السرّين وخرائط في `ci_config.py` بعد ما تحطهم.

**اللي اتعمل في الكود النهاردة:** مسار Direct Post اتضاف جنب الإنبوكس ومتقفل افتراضيًا بمتغير `TIKTOK_DIRECT_POST` (لازم 1 أو true أو yes). لما يتفتح: `auth()` بيطلب `video.publish`، و`privacy_level()` بتاخد المستويات من creator_info (الافتراضي `SELF_ONLY`، أو `TIKTOK_PRIVACY_LEVEL` لو TikTok عرضه)، و`upload()` بتبعت `post_info`. الافتراضي فضل الإنبوكس، والسبب: مسودة في الإنبوكس ينشرها بإيده علنًا أحسن من بوست خاص محدش بيشوفه. وبما إن مفيش توكن في CI، فالمسارين مش شغالين هناك دلوقتي أصلاً.

**الووترمارك (Watermark Guidelines في Content Sharing Guidelines):** العلامة «تعلم واكتشف» بترسم في `autovideo/media/video.py` عن طريق `_watermark_filter()` (سطر 333: drawtext أبيض شفاف في الركن الأيمن تحت) وبتتحقن كآخر فلتر في نفس pass الـconcat (سطر 681-682). VERIFY بيفحصها في `autovideo/pipeline/verify.py::check_watermark()` (سطر 209، 12 إطار). كان `cfg["watermark"]=false` بيطفي الفحص بس ويسيب الرسمة؛ النهاردة اتصلّح فبقى بيشيل الرسمة نفسها كمان. نسخة نضيفة مخصوصة لـTikTok (encode تاني للفيديو كله + فحص معاكس في VERIFY يتوقع غياب العلامة) اتأجلت لحد ما الحساب يتوصل فعلاً: وقت encode إضافي في كل تشغيل، لمنصة لسه ملهاش توكن ومش هتنشر قبل ما الـaudit يعدّي، مكسب من غير فايدة. ملاحظة تفضل واقفة: الإنبوكس نفسه بيرفع من نفس الـAPI، فقاعدة الووترمارك ممكن تطاله كمان، مش الـdirect post بس.
