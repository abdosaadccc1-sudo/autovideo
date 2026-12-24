# خطة النمو: من نشر آمن إلى قناة بتكبر

ملخص بالعربي لمحمد:
الفايل ده بيحوّل كلامنا عن النمو لخطة مكتوبة بترتيب. مفيش حاجة هنا هتتنفذ قبل ما
النشر يبقى آمن ومجرّب: الأول الثقة (فشل مغلق، سجل مش ضايع، اختبارات أعطال)، وبعدها
المرحلة 1 (كليبات قصيرة + إنستجرام من غير تخطي + فصول ويوتيوب)، وبعدها المرحلة 2
(اختبار عناوين وصور)، وبعدها المرحلة 3 (دخل). كل بند مكتوب فيه: بيتغيّر إيه في
الكود، ومحتاج منك إيه، وإيه اللي يخلينا نسقطه.

Written 24 December 2026. This file is the plan of record: if it is not here, it is
not decided. Order is priority order; nothing below starts before the gate above it
is met.

## The gate everything waits on

Publishing is safe and proven when all of these hold, not before:

- the failure-injection suite (`tests/test_failure_injection.py`) is green, and every
  scenario in it has been seen to fail with the old code and pass with the fix;
- an unconfirmed upload can never be discarded, retried blind, or overwritten;
- a full scheduled week has published without a duplicate, a lost record, or a silent
  success;
- a short video fails the run instead of passing quietly, unless explicitly allowed.

Only then does Phase 1 start.

---

## Phase 1 - after publishing is safe and proven

### 1.1 Auto-generated short clips from the finished video

The highest-value item. It turns the 60-second Instagram limit from a blocker into a
distribution channel, and it reuses work already paid for (script, voice, images).

What it changes in the code:
- new `autovideo/pipeline/clips.py`: pick 3-5 windows of 15-45s from the finished
  timeline. Selection score comes from what the script already knows: scene length,
  whether the scene carries a number/name/claim (fact-check data already marks these),
  and whether the scene's first sentence is a question or a hook.
- each clip gets its own hook line burned in the first three seconds: first sentence of
  the chosen scene, shortened to fit, same voice already in the audio.
- captions burned large, from the existing word-timing path (`media/audio._split_vtt`
  already produces short caption blocks), not from a new transcription pass.
- per-platform geometry: 1080x1920 for Reels/Shorts/TikTok, 1080x1080 optional, cut
  from the 1280x720 master with a subject-aware crop (the scene's image subject is
  already recorded per scene, so the crop centre is known without face detection).
- publishing: clips become their own job records with `parent_video_id`, so a failed
  clip never touches the long video's state.
- the state machine needs one new field (`clips: [...]`) and the same uncertain-upload
  discipline per clip as per video.

What it needs from him: a decision on how many clips per video and whether they publish
automatically or wait for his approval. No new account or permission.

What would make us drop it: if the crop makes the narration incomprehensible without
the surrounding scene (measurable: watch three clips end to end), or if clip publishing
triples the failure surface without a matching view lift after two weeks.

### 1.2 Instagram: trim instead of skip, and a Reels path

Today a video over the limit is skipped with a log line. That loses the platform
silently.

What it changes in the code:
- `ig_max_seconds` becomes a config key (default stays the current constant), and the
  Instagram path trims to it instead of raising `InstagramSkipped`. The trim helper
  already exists (`instagram._fix`/`_wrap_trim` produce a separate file), so this is a
  policy change, not new media code.
- a Reels path that takes a clip from 1.1 directly, so it does not depend on
  `final.mp4` being short at all.
- the skip remains only for the case where no trim is possible (file unreadable).

What it needs from him: confirmation that a trimmed Reel is acceptable (the ending gets
cut), and the current Instagram publishing permission set, which we already know is
partial.

What would make us drop it: if trimming consistently cuts the closing question and the
retention data shows the trimmed version performing worse than no Reel at all.

### 1.3 YouTube: chapters, end card, Arabic search intent

What it changes in the code:
- chapters from the script: scene starts are already recorded (`job["scene_starts"]`),
  and each scene has a chapter label, so the description gains `00:00 عنوان` lines.
  YouTube needs at least three chapters of 10s+ and the first at 00:00.
- the first chapter line is also pinned as a comment: we already have the comment scope
  (`youtube.force-ssl`) proven by the reply check.
- a fixed end card: the outro already exists as a generated clip; this adds the question
  and call to action as burned text plus the subscribe line.
- Arabic keyword work: title and description built from the topic plus the search
  intent phrases the script already names, instead of only the topic string.

What it needs from him: nothing beyond what is already connected; pinning a comment is
a write we have not exercised yet, so it needs one manual confirmation the first time.

What would make us drop it: chapters that are shorter than YouTube accepts, or a pinned
comment that reads as spam (we would see it in the first three videos).

---

## Phase 2 - once there is data to judge by

Requires at least two weeks of Phase 1 publishing with stable view data.

### 2.1 Three titles and three thumbnails, winner chosen after 48 hours

What it changes in the code: the script stage asks for three title variants; the
thumbnail generator produces three images; the job records which one shipped. After
48 hours a small job reads YouTube Analytics click-through per video and records the
winner in `history.json`. The panel shows which variant won per video.

What it needs from him: a decision on whether the switch happens automatically (rename
the video and swap the thumbnail) or only gets reported. Automatic swapping needs the
YouTube Analytics scope added to the OAuth consent.

What would make us drop it: if click-through differences stay inside noise for ten
videos, the extra model calls are not worth it.

### 2.2 Instagram stories and carousels, staggered

What it changes in the code: a second publishing shape per video (carousel of the
strongest frames, story with a link sticker), scheduled a few hours after the Reel
rather than in the same minute, with its own uncertain-upload flags.

What it needs from him: the Instagram content-publishing permission set that is
currently missing (`pages_manage_engagement`, `pages_read_user_content`), and a
decision on the stagger.

What would make us drop it: if the account's reach does not move after a month, or if
the extra permission requests keep failing.

### 2.3 Per-content-type performance tracking

What it changes in the code: a small table in `history.json` per video (views, saves,
shares, watch time) refreshed daily, and a report that ranks content shapes (topic
family, hook type, length band). This is what feeds 1.1's selection score.

What it needs from him: the same analytics scope as 2.1.

What would make us drop it: nothing; this is the measurement everything else depends
on. If the API access is refused, fall back to manual entry from the app.

---

## Phase 3 - only after a month of steady publishing

### 3.1 Affiliate links and digital products

What it changes in the code: a per-video link block in the description (already
generated by `text.build_description`), and a record of which links shipped where.

What it needs from him: the affiliate accounts themselves, and a decision on disclosure
wording in Arabic.

What would make us drop it: if disclosure makes the description read like an ad, or if
the platforms' policies on affiliate links in the description tighten.

### 3.2 A simple performance panel

What it changes in the code: a read-only page in the existing panel (`autovideo/panel`)
showing the last 30 videos, their shapes and their numbers, plus the current OpenRouter
and Gemini budget lines so a bad day is explainable at a glance.

What it needs from him: nothing.

What would make us drop it: nothing; it replaces guesswork.

---

## What is explicitly not in this plan

- Paid traffic. It hides whether the content works.
- Buying a bigger model tier. The free routing already covers the text roles; quality
  is measured per role, not assumed.
- Growing the hadith list by guessing. It stays small and explicit until he supplies
  trusted sources.

---

## من يشغّل ماذا

قاعدة واحدة فوق الكل: **Instinct هو الوحيد اللي بيدمج على main**. أي حد تاني
بيشتغل على فرع، وبيسلّم patch، والدمج بيحصل من مكان واحد.

| مين | الفرع | الملفات اللي يلمسها | بيسلّم إيه |
| --- | --- | --- | --- |
| Instinct | `main` (عن طريق apply-patch) | `autovideo/pipeline/**`, `autovideo/publish/**`, `autovideo/media/**`, `autovideo/script/**`, `.github/workflows/**`, `tests/**` | diff + عدد الاختبارات + ملخص عربي، وبعد الدمج: commit والـrun |
| Muse | `muse/analytics` | `autovideo/analytics/**` (جديد), `docs/analytics.md`, `tests/test_analytics*` | تقرير أرقام + patch للقراءة بس، ومابيلمسش مسار النشر ولا الـworkflows |
| ChatGPT | `chatgpt/comments` | `autovideo/publish/comments.py` (جديد), `tests/test_comments*`, وبعدها `autovideo/money/**` | patch محدود + وصف التغيير؛ الدمج والـrun على Instinct |
| موديلات خارجية (OpenRouter وغيره) | بدون فرع | مفيش ملفات | مراجعة/رأي تاني بس: ملاحظات، مش commits |

حدود مشتركة: مفيش حد بيعدّل `state.json` أو `history.json` باليد، ومفيش حد
بيشغّل نشر حقيقي غير Instinct، وأي patch بيتطبق لازم يعدّي الـsuite كامل قبل
الدمج. اللي بيخرج عن الفروع دي بيترفض من غير نقاش.

## الأرباح - الواقع والأرقام

قبل أي كلام عن فلوس: **إعلانات يوتيوب مش متاحة غير بعد 1000 مشترك، ومعاها
4000 ساعة مشاهدة عامة في 12 شهر (أو 10 مليون مشاهدة شورتس في 90 يوم)**. يعني
الـ90 يوم الجايين مش عن الإعلانات، هم عن النشر اليومي وبناء وقت المشاهدة.
في مصر فيه وصول أبكر لـ«دعم الجمهور» و«Shopping» عن طريق الـYPP الموسّع، لكن
عائد الإعلانات نفسه لسه محتاج الأرقام دي. المصدر: صفحات يوتيوب الرسمية
(support.google.com/youtube/answer/72851 و 13429240).

الترتيب حسب اللي بيبقى متاح امتى:

1. **لينكات أفلييت في الوصف** - متاحة من أول يوم، مفيش حد أدنى.
   محتاج منه: حساب أفلييت واحد موثوق (أمازون أو متجر عربي) وموافقته على صيغة
   الإفصاح. محتاج في الكود: بلوك لينكات في `text.build_description` وسجل
   لمين اتنشر فين. نسقطه لو الوصف بقى يقرا كإعلان أو المنصة منعت اللينكات.
2. **دعوة في تعليق مثبّت** - متاحة من أول يوم كمان.
   محتاج منه: مفيش. محتاج في الكود: تثبيت تعليق أول بعد النشر (الصلاحية
   موجودة، ومحتاجة تأكيد يدوي أول مرة). نسقطه لو التعليق اتقرا كسبام.
3. **AdSense** - بعد 1000 مشترك و4000 ساعة.
   محتاج منه: حساب AdSense مربوط بالقناة وقبول شروط الـYPP. محتاج في الكود:
   مفيش تقريبًا، غير إننا نقرا الإيراد في تقرير لو حب. مابننسقطهوش: هو النتيجة،
   مش خطة.
4. **منتجات رقمية** - بعد ما يبقى فيه جمهور بيرجع (مش بس مشاهدات).
   محتاج منه: قرار إيه اللي يتبيع (ملفات، سلاسل، نسخ PDF) وسعره. محتاج في
   الكود: صفحة بسيطة ولينك في الوصف. نسقطه لو مفيش تفاعل بعد شهرين من العرض.
5. **رعاية (Sponsorship)** - آخر حاجة، وبعد ما يبقى فيه أرقام تتعرض.
   محتاج منه: عرض الأرقام وقراره. محتاج في الكود: تقرير أرقام جاهز للإرسال.
   نسقطه لو المنتج مش مناسب للمحتوى الديني أو العرض بيبوّظ الثقة.

**بصراحة تامة: مفيش حاجة في القسم ده تستاهل تتبني قبل ما القناة تنشر يوميًا
وتكسب وقت مشاهدة.** الكود اللي بيتكتب قبل كده بيبقى تخمين، والأرقام اللي
هتيجي بعده هي اللي تقول إيه يستاهل.
