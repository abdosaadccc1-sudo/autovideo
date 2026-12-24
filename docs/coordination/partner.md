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
