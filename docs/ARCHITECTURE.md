# معمارية autovideo — وصف الواقع الحالي

ده وصف للنظام **زي ما هو شغال النهاردة**، مش خطة. كل حاجة هنا اتأكدت من الملفات على `main`.
لو الكود اتغيّر، الملف ده لازم يتغيّر معاه.

---

## ١) مصادر الحقيقة

| الحاجة | المصدر | ملاحظة |
|---|---|---|
| **الجدولة** | `ops/scheduler/worker.js` (`SCHEDULE`) + `config/schedules.json` | الـWorker على Cloudflare هو اللي بيطلق، مش cron بتاع جيت هب. الاختبار `test_schedules_match_worker` بيفشل لو الاتنين اختلفوا. |
| **سجل النشر** | `history.json` | كل صف: `date`، `topic`، `type`، ومعرّفات/حالة كل منصة (`yt`, `fb`, `ig`, `tt`). النسخة المدفوعة مقلّمة (`HISTORY_KEEP`). |
| **حالة التشغيل** | `state.json` | المهمة الحالية، القفل، الدوران (rotation) بين المواضيع. |
| **سجل تجهيز الفيديو** | `prep/<date>-<slot>.json` | `status`، `publish_at`، `lead_hours`، `published`، `problems`. |
| **سجل الكاروسيل** | `carousel/<date>-<HHMM>.json` | `line`، `slot`، `post_id`، `permalink`، `media_id`، `slides`. |
| **سجل التعليقات** | `comments_queue.json` + `comments_log.jsonl` | قرار لكل تعليق، وحالة الرد (`sent`/`dry_run`). |
| **سجلات مسارات قديمة** | `adhkar_done.json`، `quran_history.json` | لسه بتتكتب من مسارات قديمة؛ سطر adhkar في الملخص بيقرا من `carousel/` مش منها. |

**قاعدة:** أي حاجة بتتقرا بعد التشغيل (ملخص، Issue، مراجعة) بتتقرا من الملفات دي، مش من صفحة الرن.

---

## ٢) الجدولة — من الـcron للـdispatch

- **المExecutor:** Cloudflare Worker `autovideo-scheduler` (`ops/scheduler/worker.js`). عنده cron واحد كل نص ساعة، وبيحوّل الوقت لسلوت بتوقيت القاهرة (`slotKey` من `Africa/Cairo`، مش UTC+2 ثابت).
- **جدول السلوتات (من `SCHEDULE`):**

| القاهرة | السلوت | الووركفلو | المدخلات |
|---|---|---|---|
| 05:30 | أذكار الصباح | `pipelines.yml` | `pipeline=adhkar`, `adhkar_category=0` |
| 06:30 | قرآن | `pipelines.yml` | `pipeline=quran` |
| 07:30 | حكم | `pipelines.yml` | `pipeline=quotes` |
| 08:30 | فيديو | `main.yml` | `publish=true`, `stage=full`, `privacy=public` |
| 15:00 | كاروسيل | `pipelines.yml` | `pipeline=carousel`, `slot_hour=15` |
| 17:00 | أذكار المساء | `pipelines.yml` | `pipeline=adhkar`, `adhkar_category=0` |
| 22:00 | دعاء قبل النوم | `pipelines.yml` | `pipeline=adhkar`, `adhkar_category=1` |

- **التجهيز المسبق:** لأي سلوت على `main.yml`، الـWorker بيبعت تشغيل `mode=prep` قبل الموعد بـ`PREP_LEAD_MIN = 10*60` دقيقة (١٠ ساعات) — يعني تجهيز فيديو ٠٨:٣٠ بيتبعت ٢٢:٣٠ الليلة اللي قبلها.
- **`slot_hour`:** الـWorker بيبعته مع سلوتات الكاروسيل والأذكار. `autovideo/carousel/auto.py` بيحدد النوع (أذكار/آية) من الساعة دي مش من ساعة بدء التشغيل — عشان تأخير الطابور مايقلبش النوع.
- **شبكة الأمان (catch-up):** `watchdog.yml` (اسمه `catch-up`) بيشتغل ٠٨:٤٣ UTC، وبيرمي `main.yml` **بس لو** مفيش تشغيل `main.yml` في آخر ٢٤ ساعة **و** مفيش تشغيل نشط.
- **الطابور:** كل الووركفلوز اللي بتلمس الحالة على `concurrency: autovideo-state` — يعني تشغيلين مايشتغلوش في نفس الوقت على نفس الحالة.

---

## ٣) مسار النشر — من الـdispatch للرفع

### الفيديو (٠٨:٣٠)
1. الـWorker يبعت `mode=prep` (٢٢:٣٠ الليلة اللي قبلها) → `main.yml` بيبني الفيديو ويكتب `prep/<date>-video.json` بحالة `ready` و`publish_at`.
2. الـWorker يبعت `mode=publish` الساعة ٠٨:٣٠ → `main.yml` بينشر: يوتيوب (خصوصية `public` من مدخل السلوت)، فيسبوك، إنستجرام، تيك توك.
3. `state_commit` بيحفظ `state.json` و`history.json` ويدفعهم على `main`.
4. `run-summary` بيقرا السجلات ويكتب ملخص الرن.

### الأذكار / القرآن / الحكم
`pipelines.yml` بيشغّل المسار المطلوب (`autovideo/adhkar/auto.py`، `quran/auto.py`، `quotes/auto.py`)، والنشر مقفول إلا لو `publish=true`، وبعدها نفس خطوة الحفظ.

### الكاروسيل (١٥:٠٠)
`pipelines.yml` → `carousel/auto.py`: شرائح محلية → ألبوم فيسبوك → كاروسيل إنستجرام (بيرفع على `carousel-assets` ويستنى الحاوية `FINISHED` قبل `media_publish`). النتيجة بتتكتب في `/tmp/carousel_result.json`، و`state_commit.save_carousel_result()` بيحوّلها لسجل دايم في `carousel/`.

### التعليقات
`comments.yml` → `autovideo/comments.py`: يقرا التعليقات، يصنّفها (`classify`)، يبني قايمة قرارات (`reply`/`skip`/`escalate`)، وينشر الردود لو `publish=true`. السجل في `comments_queue.json` و`comments_log.jsonl`.

---

## ٤) منع التكرار — كل طبقة ووظيفتها

| الطبقة | فين | بتمنع إيه |
|---|---|---|
| قفل السلوت اليومي | `history.published_today(slot_key)` | نشر تاني لنفس السلوت في نفس اليوم |
| ماركر السلوت | `#أذكار` / `#وقفة_مع_آية` من `slot_marker` | نشر نفس النوع مرتين لما الساعة تتغيّر |
| بوابة الحداثة | `autovideo/publish/fresh.py` | رفع ملف قديم موجود في مجلد الخرج |
| سجل الكاروسيل | `carousel/<date>-<HHMM>.json` | إعادة نشر كاروسيل اتنشر (وكمان بيثبت المعرّفات) |
| `already_published` | مسار الكاروسيل | إعادة استخدام بوست موجود بدل نشر جديد |
| طابور الـconcurrency | `autovideo-state` | تشغيلين في نفس الوقت على نفس الحالة |

---

## ٥) تسجيل المعرّفات

- **الكاروسيل:** كامل — `post_id`، `permalink`، `media_id`، `slides`.
- **الفيديو:** `prep/*.json` فيه `published.video_id` و`fb_video_id`، و`history.json` فيه نفس المعرّفات.
- **الأذكار/القرآن/الحكم:** لسه بيكتب `yt: "ok"` / `fb: "ok"` **من غير معرّفات** — ده موضوع Issue #116.

---

## ٦) الفحوصات

| الووركفلو | بيشتغل امتى | بيعمل إيه |
|---|---|---|
| `tests-branch` | كل PR + كل دفعة على main | `python -m unittest discover -s tests` |
| `keys-check` | كل اتنين ٠٧:٠٠ UTC + يدوي | بيختبر كل مفتاح حي (يوتيوب، فيسبوك، إنستجرام، Gemini، Pixabay، Cloudflare) |
| `run-summary` | بعد كل تشغيل لـ`autovideo` + يدوي | ٤ سطور: فيديو، أذكار، قرآن، اقتباس |
| `watchdog` (catch-up) | ٠٨:٤٣ UTC | يعوّض يوم كامل ضاع |

---

## ٧) نقاط الفشل المعروفة (وقتها وحالها)

1. **`cancel-in-progress` على `tests-branch`:** دمجتين ورا بعض = تشغيل الأول بيتلغي، فمفيش تحقق مستقل ليه. الحل المعتاد: الانتظار بين الدمجات.
2. **`state_commit` بيدفع على `main` مباشرة:** أي branch protection بتمنع الدفع المباشر هتوقف الحفظ اليومي — عشان كده الحماية مؤجلة.
3. **`apply-patch` كان بيقدر يدفع على `main`:** اتعطّل (حالته `disabled_manually`). التحصين الدائم (branch إجباري + رفض main) محتاج تعديل YAML وصلاحية `workflows`.
4. **إنستجرام:** فشل `media_publish` بكود 9007 قبل ما الحاوية تخلص — اتصلح في #99/#100.
5. **ستوري فيسبوك:** فشل 6000/1363130 (الفيديو مش موجود وقت الـfinish) — اتصلح في #121.
6. **إعادة رفع نفس الريل:** `_latest_video` كان بياخد آخر ملف في المجلد — اتصلح في #123.
7. **الـdispatcher:** قاعدة «مفيش `main.yml` في آخر ٣ ساعات ⇒ احتياطي» ضربت مرة وأخّرت سلوت ٨:٣٠. القاعدة اتعدّلت في تعليمات الوكيل، لكنها **مش في الكود** (Issue #120).
8. **أسرار في تاريخ الريبو:** `config.json` و`tiktok_token.json` و`adhkar_cron.log` اتكومتوا بقيم حقيقية — Issue #128.

---

## ٨) قواعد ثابتة

- `main.yml` و`worker.js` و`build.py` و`desc.py` و`orchestrator.py` و`publish/` — مسار نشر حسّاس، أي تعديل فيه بيتنسّق قبل التنفيذ.
- **مفيش أسرار في الريبو:** `config.json` في `.gitignore`، والأسرار في GitHub Secrets، و`tests/test_no_secrets_in_repo.py` بيحرس `HEAD`.
- **الريبو عام:** أي حاجة بتتكتب هنا بتتقرا من أي حد.
- **مفيش دمج على `main` بدون مراجعة** — و`apply-patch` متعطّل.

---

## ٩) نقاط تحتاج مراجعة، مش خطر

1. **`carousel-backgrounds.yml` و`carousel-bg-sync.yml` بيعملوا نفس الحاجة** — نفس الملفات (`autovideo/data/backgrounds`)، نفس رسالة الكوميت. واحد منهم بقايا من نسختين، والاتنين بيدفعوا على `main` مباشرة.
2. **`stories-verify.yml` بيعمل force-push على فرع `stories-preview`** — مش `main`، بس force-push على فرع مشترك ممكن يمسح شغل حد.

الاتنين مش أولوية، وأي تغيير فيهم بيتنسّق قبل التنفيذ (زي أي تعديل على ووركفلوز).
