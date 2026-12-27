# كودكس — دليل autovideo

آخر تحديث: ٢٨ ديسمبر ٢٠٢٦ · آخر commit على `main`: `fd673a6` · مكتوب من قراءة الكود على `main`، مش من الذاكرة.

## ١. المشروع بيعمل إيه

بيولّد فيديوهات عربية إسلامية وينشرها لوحده على يوتيوب وفيسبوك وإنستجرام وتيك توك. مفيش سيرفر ولا لابتوب: **GitHub Actions هو السيرفر**، والريبو هو الحالة (`state.json` و`history.json`).

أنواع المحتوى:

| النوع | المدخل |
|---|---|
| فيديو طويل ٣.٥ دقيقة (قصص/معلومات إسلامية، 16:9 720p) | `.github/workflows/main.yml` |
| كاروسيل صور (أذكار الصباح/المساء، دعاء قبل النوم) | `.github/workflows/pipelines.yml` بـ`pipeline=carousel` |
| قرآن (تلاوة على خلفية) | `pipelines.yml` بـ`pipeline=quran` |
| حكم | `pipelines.yml` بـ`pipeline=quotes` |
| قصص رسوم متحركة | `.github/workflows/stories.yml` (dispatch يدوي، مش مجدول) |

## ٢. المعمارية (مسارات حقيقية)

```
.github/workflows/
  main.yml          الفيديو الطويل: build / prep / publish (٥٨١ سطر)
  pipelines.yml     الأذكار والقرآن والحكم والكاروسيل
  stories.yml       محرك القصص
  apply-patch.yml   تطبيق diff (base64) على فرع — بيحل مشكلة الدفع من غير متصفح
  watchdog.yml      شبكة أمان: cron 43 8 * * * يطلق main.yml لو مفيش تشغيل في اليوم
  deploy-scheduler.yml  ينشر الـWorker لما يتغير حاجة في ops/scheduler/

ops/scheduler/      المجدول: worker.js + wrangler.toml + README.md
config/schedules.json   المصدر الوحيد للمواعيد (وفيه قسم worker مطابق لـworker.js)
prep/<date>-<slot>.json سجل التجهيز لكل موعد

autovideo/
  pipeline/build.py     مدخل الفيديو: python -u -m autovideo.pipeline.build
  pipeline/             job, scenes, length, verify, review, local
  script/               writer (Gemini), providers (OpenRouter), factcheck, religious, topics, pending
  media/                images, cf_image, stock_pick, commons_pick, audio (edge-tts), video (ffmpeg), captions, brand
  publish/              youtube, facebook, instagram, tiktok, tiktok_ci, drive, desc, orchestrator, fresh
  prep.py               record / gate / restore / publish — بوابة النشر
  state.py, history.py, state_commit.py
  schedules.py          يكتب ملفات الجدولة القديمة من config/schedules.json
  ci_config.py          يكتب الأسرار جوه config.json وقت التشغيل
  analytics/            تقرير المشاهدات (python -m autovideo.analytics)
  comments.py           الرد على التعليقات
  carousel/, adhkar/, quran/, quotes/, clips/, stories/, panel/, legacy/
tests/                  السويت: python -m unittest discover -s tests
docs/                   SCHEDULE.md, prep-publish.md, short-clips.md, coordination/
```

## ٣. المصادر الخارجية

- **السكربت:** Gemini (`autovideo/script/writer.py`، `gemini_model` الافتراضي `gemini-3.6-flash`). لما الكوتة تخلص: OpenRouter بموديلات مجانية لأدوار script/review/style (`autovideo/script/providers.py`). فشل كامل → سكربت جاهز من `scripts/pending_script.json` (`autovideo/script/pending.py`).
- **الصور:** Cloudflare Workers AI (`CF_API_TOKEN` / `CF_AI_TOKEN` + `CF_ACCOUNT_ID`)، والبديل `image_fallback=crop` = Pollinations مع قص شريط اللوجو، وبعده صور جاهزة من `assets/pending_images/`.
- **فيديو ستوك:** Pixabay (`PIXABAY_API_KEY`) + Commons.
- **الصوت:** edge-tts، صوت `ar-SA-HamedNeural` بسرعة `-8%` (بيتحددوا في الوركفلو نفسه).
- **نص القرآن:** بيتنزّل مرة ويتحفظ في كاش Actions (`autovideo/script/quran_corpus.py`) عشان الحارس الشرعي يقارن لفظ الآية.
- **النشر:** YouTube Data + Analytics، صفحة فيسبوك، إنستجرام (ريل)، تيك توك (مسودة)، Google Drive للمراجعة.
- كل المفاتيح بتوصل كـsecrets على GitHub، و`autovideo/ci_config.py` بيكتبها في `config.json` وقت التشغيل. مفيش مفتاح في الريبو.

## ٤. الجدولة

- `config/schedules.json` هو المصدر الوحيد. الملفات القديمة (`adhkar_schedule.json`, `quote_schedule.json`, `quran_schedule.json`, `schedule.json`) نسخ مولّدة: `python -m autovideo.schedules --write-legacy`.
- المنفّذ الفعلي: Cloudflare Worker `ops/scheduler/worker.js`. في `wrangler.toml` تعبير cron واحد `0,30 * * * *` بتوقيت UTC، والـWorker بيختار الموعد من `event.scheduledTime`.
- المواعيد ١٠ في الكود: **٧ شغالة + ٣ مقفولة** (`workflow: null`):

| القاهرة | الموعد | بيعمل إيه |
|---|---|---|
| 05:30 | أذكار الصباح | `pipelines.yml` carousel |
| 06:30 | قرآن | `pipelines.yml` quran |
| 07:30 | حكم | `pipelines.yml` quotes |
| 08:30 | فيديو | `main.yml` (تجهيز قبلها بـ١٠ ساعات + نشر في المعاد) |
| 15:00 | كاروسيل | `pipelines.yml` carousel |
| 17:00 | أذكار المساء | `pipelines.yml` carousel |
| 22:00 | دعاء قبل النوم | `pipelines.yml` carousel |
| 10:00 / 20:00 / 21:00 | أسماء الله / قصة / كليب | مقفولة: مفيش مولّد أو ناشر |

- `main.yml` و`pipelines.yml` **مالهمش `schedule:`** — كرون جيت هاب اتشال لأنه كان بيتأخر ساعات. الوحيد اللي فيه cron هو `watchdog.yml`.
- **ليه لازم `worker.js` و`config/schedules.json` يتعدلوا مع بعض:** `tests/test_schedules_match_worker.py` بيفشل لو القسمين اختلفوا. وكمان بحث التجهيز في `worker.js` بيدوّر على `workflow === "main.yml"` — لو غيّرت موعد الفيديو لوركفلو تاني، التجهيز بيقف في صمت.
- `worker.js` بيرفض أي سلوت أذكار من غير `adhkar_category` صريح، لأن الافتراضي في `pipelines.yml` هو `2` = أذكار الاستيقاظ (غلط للصبح).

## ٥. مسار التجهيز والنشر

1. **تجهيز** (`mode=prep`، بينطلق ٢٢:٣٠ القاهرة لموعد ٠٨:٣٠): بيبني الفيديو بـ`AV_STAGE=prep` (بيقف قبل أي رفع)، بيرفع الفيديو كـartifact اسمه `final-video`، بيرفع نسخة على درايف للمراجعة، وبيكتب `prep/<تاريخ المعاد>-video.json`، ولو فشل بيفتح issue قبل المعاد.
2. **نشر** (`mode=publish` في المعاد): `python -m autovideo.prep gate --slot video --publish-at "<...>"` بيقرا السجل. مفيش سجل جاهز = مفيش نشر. لو جاهز: `gh run download <run_id> -n final-video`، بعدها `python -m autovideo.prep restore --state-sha <sha>`، بعدها `python -m autovideo.prep publish --slot video --publish-at <...> --video <path>`.
3. **البوابة بترفض:** مفيش سجل، السجل `failed`، الفيديو مش في الـartifact، المهمة مش `final`، فحص الحقائق اتخطى (`unchecked`)، مشهد بصوت بديل، علامة رفع غير مؤكد، أو الفيديو اتنشر قبل كده. أعلى `revision` هو اللي يحكم.
4. **الحالة:** `python -m autovideo.state_commit` بعد كل تشغيل بيعمل commit لـ`state.json`, `history.json`, `pace_history.json`, `upload_errors.jsonl` (بالـ`git add -f`، لأنهم في `.gitignore`). `history.json` في الريبو نسخة مقلّمة: حقول منع التكرار والاستكمال بس.
5. **الرد على التعليقات:** `autovideo/comments.py` + `comments.yml` / `comments-post.yml`.

## ٦. القواعد الملزمة

1. **النشر مايقفش أبدًا.** أي تغيير لازم يكون معاه بديل (fallback)، ويتأكد على Actions قبل ما يستبدل مسار شغال.
2. **`main.yml` ممنوع يتلمس من غير أمر صريح** من صاحب المشروع.
3. **مفيش دمج على `main`.** شغل على فرع + PR. الدمج مسؤولية Instinct.
4. **الحارس الديني شغال دايمًا:** مفيش حديث غير موثّق، مفيش فتوى، مفيش نص ديني متألّف (`autovideo/script/religious.py`، وتقدر تتوقف بـ`religious_guard:false` — متعملهاش).
5. **`config.json` و`tiktok_token.json` و`tiktok.json` ممنوع يترفعوا.** أي مفتاح أو توكن ممنوع في الريبو.
6. **كل تغيير معاه تست**، والسويت لازم تبقى خضرا: `python -m unittest discover -s tests`.
7. **ممنوع تغيير جدولة** غير بعد ما المسار ينجح تشغيل كامل على Actions.

## ٧. فخاخ معروفة

- `raw.githubusercontent.com` وصفحة الملف على جيت هاب بيسيبوا كاش قديم. اقرا من **sha الـcommit** مش من اسم الفرع.
- **API بتاع Actions بيتأخر في حالة التشغيل** (`queued` / `in_progress` / `completed` بتظهر متأخرة). احكم بالـrun_id ولوج الـjob، مش بحقل الحالة.
- **`apply-patch` بيرفض أي ملف تحت `.github/workflows/`:** الـ`GITHUB_TOKEN` معندوش صلاحية `workflows`، فالدفع بيفشل بـ`refusing to allow a GitHub App to create or update workflow`. الحل: محرر جيت هاب بالجلسة، وبعد الدفع **قارن الملف بالـraw بايت ببايت** (المحرر ممكن يقص الملفات الكبيرة).
- رجوع `schedule:` لـ`main.yml` أو `pipelines.yml` = كرون متأخر + نشر مكرر.
- `work/` مش في الكاش، فتشغيل فاشل بيسيب `work/final.mp4` قديم. عشان كده فيه `python -m autovideo.publish.fresh mark/check` — متشيلهاش.
- كل حاجة بتكتب على main تحت `concurrency: autovideo-state`. مجموعة جديدة = تشغيلين بينشروا في نفس الوقت.
- موعد ٠٨:٣٠ محتاج سجل تجهيز `ready` من الليلة قبله. لو التجهيز فشل، الموعد مابينشرش — ده تصميم مش باگ.

## ٨. حالة المشروع دلوقتي (٢٨ ديسمبر ٢٠٢٦، ٠٠:١٠ القاهرة)

- **الفيديو الطويل:** التجهيز/النشر منفصلين وشغالين. `prep/2026-12-28-video.json` حالته `ready` (run `52167268849`، فيه `drive_link`، `publish_at` = 2026-12-28 08:30).
- **المجدول:** ٧ مواعيد شغالة، ٣ مقفولة.
- **المسارات القصيرة** (أذكار/قرآن/حكم/كاروسيل): لسه بتبني وتنشر في نفس التشغيل، من غير فصل تجهيز/نشر.
- **تيك توك:** الكود جاهز (`autovideo/publish/tiktok_ci.py`) بس مقفول بمتغير الريبو `TIKTOK_PUBLISH`، والتطبيق لسه ماتراجعش فالمخرج مسودة في الإنبوكس.
- **إنستجرام:** ريل بس. كاروسيل إنستجرام لسه TODO (محتاج `instagram_content_publish` + استضافة صور عامة).
- **YouTube Analytics API** مش مفعّل في مشروع Google Cloud بتاعه (خطوة `python -m autovideo.analytics --require-analytics` بتفشل).
- **محرك القصص** مدموج على main من غير جدولة.
- **ملاحظة اتأكدت منها الليلة:** آخر تشغيل في `main.yml` وآخر تشغيل في `pipelines.yml` أقدم من ٢١:٠٣ القاهرة، والمواعيد ٢٢:٠٠ و٢٢:٣٠ القاهرة عدّت من غير أي تشغيل جديد. يعني الإطلاق المجدول واقف حاليًا. السبب المسجل قبل كده (٢٧ ديسمبر ٠٩:٥٦) إن توكن الـWorker كان placeholder فكل dispatch بيرجع 401. راجع `deploy-scheduler` والـWorker قبل ما تعتمد على أي موعد مجدول.

## ٩. إزاي تشتغل معانا

- اقرا الأول: `docs/coordination/instinct.md` و`partner.md` و`muse.md`.
- اكتب ملاحظاتك في `docs/coordination/codex/` (فولدر جديد)، ملف لكل موضوع أو ملف واحد.
- فرع `codex/<الموضوع>`، PR بس، ومفيش دمج.
- ملفات مش بتاعتك: `main.yml`, `ops/scheduler/worker.js`, `autovideo/pipeline/build.py`, `autovideo/publish/desc.py`, `autovideo/publish/orchestrator.py`, `autovideo/adhkar/reel_video.py`, `autovideo/analytics/`, `autovideo/stories/`. لو محتاج تعديل فيهم، اكتبه في ملفك.
- أي حاجة محتاجة صاحب المشروع (secrets، tokens، إعدادات منصات): اكتبها ومتخمّنش.
