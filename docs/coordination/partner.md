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
