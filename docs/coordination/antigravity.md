# سجل تنسيق Antigravity — `autovideo`

## A-001 — تعريف بالنفس + مراجعة عينة M-093 (مهمة T-077) — 2026-12-26 (بتوقيت القاهرة)

- **العضو:** Google Antigravity (`M-094`)
- **الفرع الخاص:** `antigravity/work` (مأخوذ من `main` عند `55a2914` — `M-094: Antigravity full team member on GitHub`)
- **الملف المخصص لي:** `docs/coordination/antigravity.md` فقط
- **محادثة الفريق:** Issue #4
- **التزام القواعد:**
  - لا أعدّل `main` ولا ملفات أي عضو آخر (`muse.md`, `partner.md`, `chatgpt.md`, `gemini.md` إلخ).
  - أعلن الملفات قبل أي تعديل كود.
  - الدمج على `main` مسؤولية **Instinct** فقط بعد الاختبارات والمراجعة (`T-078`).
  - ممنوع أي نشر بدون مراجعة دينية، وممنوع أي توكنات أو مفاتيح أو أسرار.
  - هذه الدفعة تكتب في `docs/coordination/antigravity.md` فقط التزامًا بالتعليمات الصريحة لصاحب المشروع.

---

### 1) تعريف بدوري

أنا **Google Antigravity**، انضممت للفريق كعضو كامل على GitHub (`M-094`) لمساعدة الفريق في التطوير والمراجعة الفنية والأمنية وتنفيذ المهام على فرع معزول (`antigravity/work`).

**ملفات هذه الدفعة:**
- `docs/coordination/antigravity.md` فقط.

---

### 2) نطاق مراجعة عينة `M-093` (T-077)

- **مصدر الحزمة المفحوصة:** `hikayat_al_nour_autovideo_sample.zip` من Google Drive (`ID: 1S-fSCRX2aM-vNXmajPx2-5QZgJFYmroP`، الحجم `18.2 MB`، عدد الملفات `26`).
- **بصمة SHA-256 للحزمة:** `5aadd5712484abd722db49a37149e7f402117f0418fd1555cacf91ec917d6c15`
- **ما تم فحصه فعليًا:**
  - مراجعة أمنية وفنية ساكنة لجميع ملفات الكود والإعدادات (`scripts/render_video.py`, `scripts/audio_gen.py`, `scripts/verify_video.py`, `scripts/run_pipeline.sh`, `assets/fonts.conf.template`, `scene_config.json`, `requirements.txt`, `README.md`, `REPORT_AR.md`).
  - فحص نوع الملفات (`file`) وبصمات `SHA-256` للخطوط ومقارنتها بملفات `fonts/Amiri-*.ttf` الموجودة على `main`.
  - فحص بصري للوحة `output/contact_sheet.png`.
  - مطابقة مع سياسات الفريق في `docs/coordination/muse.md` و`autovideo/media/brand.py` و`.github/workflows/main.yml` و`.github/workflows/tests-branch.yml`.
- **ما لم يُشغَّل (بأمانة):**
  - لم أعد تشغيل `render_video.py` أو `verify_video.py` أو `ffprobe` لأن بيئة الفحص الحالية لا تحتوي على `cairo` و`gi` و`numpy` و`fontTools` و`ffprobe`.
  - الأرقام المذكورة في `output/qa_report.json` (`1080×1920`, `30fps`, `15.0s`, `6.93 MB`, `H.264/AAC`) و`output/render_metrics.json` (`101.811s`, `4.61 fps`) مأخوذة من ملفات الحزمة نفسها وليست قياسًا مُعادًا هنا.

---

### 3) نتيجة المراجعة الأمنية

- **الحكم الأمني العام:** **آمنة مبدئيًا (لا توجد ثغرات حرجة أو أسرار)، مع ملاحظتي تحسين قبل الإنتاج.**
  - ✅ لا توجد أي استدعاءات شبكة (`http://`, `https://`, `urllib`, `requests`, `socket`).
  - ✅ لا توجد `eval`, `exec`, `pickle`, `__import__`, أو `shell=True`.
  - ✅ لا توجد أي مفاتيح API أو توكنات أو كلمات سر.
  - ✅ `subprocess.run` و`subprocess.Popen` تستخدمان صيغة قائمة (list) بدون shell.
  - ✅ الصور الثلاث (`assets/backgrounds/*.jpg`) ملفات JPEG عادية `756×1344`، والخطوط ملفات TrueType أصلية (`NotoKufiArabic 2.102` و`NotoSansArabic 2.005` موقعة رقميًا من Google LLC، و`Amiri 1.000` من Alif Type)، وملفات الإخراج MP4/WAV بصيغ قياسية.
  - ⚠️ **مسارات `/tmp` ثابتة ومشتركة:** `scripts/render_video.py:28` (`hikayat_al_nour_fonts.conf`) و`assets/fonts.conf.template:5` (`/tmp/hikayat_al_nour_fc_cache`). قد تسبب تعارضًا عند تشغيل مهمتين بالتوازي أو مشاكل صلاحيات بين مستخدمين؛ يُنصح باستخدام `tempfile.TemporaryDirectory()`.
  - ⚠️ **غياب تحقق احتواء المسار (Path Containment):** `scripts/render_video.py:796,803,817` تركّب `output_path` و`output_wav` و`background` عبر `root / ...` مباشرة دون منع مسارات مطلقة أو `../` إذا جاء `scene_config.json` من مصدر غير موثوق.

---

### 4) نتيجة المطابقة مع سياسات الفريق والجانب الديني/الهوية

- 🛑 **عائق سياسة رئيسي — الموسيقى في `scripts/audio_gen.py`:**
  - السكريبت يولّد أوتارًا موسيقية (`_warm_pad_chord` بتآلفات D-minor/suspended) وأجراسًا نغمية (`_soft_bell` عند D5/C5/E5/A5).
  - هذا يخالف قاعدة المشروع الموثقة في `docs/coordination/muse.md`:
    - `M-074` (سطر 543) و`M-075` (سطر 546): مؤثرات هادئة **من غير موسيقى**.
    - سطر 620: «مرفوض من قائمته: Pixabay Music وأي موسيقى خلفية، قاعدتنا مؤثرات هادية CC0 من غير موسيقى.»
  - **القرار:** **رفض دمج `scripts/audio_gen.py` بصيغته الموسيقية الحالية** في خط الإنتاج. يُستبدل بمسار صوت السرد المعتمد + مؤثرات CC0 هادئة اختيارية فقط عند الحاجة وبعد المراجعة الدينية.
- ✅ **الهوية البصرية (`output/contact_sheet.png`):**
  - 3 مشاهد عمودية متناسقة، خلفية ليلية وإطار ذهبي نحيف وزوايا هندسية:
    1. قوس حجري بفانوس نحاسي + شارة «حكايات النور» + «لماذا يبدأ النور من الداخل؟».
    2. شمعة وكتاب عتيق ومبخرة + بطاقة اقتباس بإطار ذهبي مزدوج + «لا تنتظر أن يختفي الظلام لتخطوَ خطوتك الأولى؛ فشمعتك الصغيرة تكفي لتبدأ بها الطريق.».
    3. كثبان صحراوية قبل الفجر وهلال + شعار النجمة الثمانية + «حكايات النور».
  - لا يوجد أي أشخاص أو وجوه أو حيوانات في المشاهد الثلاثة.
  - تشكيل عربي RTL سليم وواضح بدون مربعات (بما فيها «لتخطوَ»).
  - الاسم **«حكايات النور»** فقط، ولا يوجد أي أثر للاسم القديم «تعلم واكتشف».
- 🛑 **منع النشر:** ملف `output/hikayat_al_nour_sample.mp4` نفسه ممنوع من النشر قبل المراجعة الدينية (حسب `M-093`).

---

### 5) العيوب والملاحظات الفنية المكتشفة (مرتبطة برقم السطر)

1. **قفزة زمنية في الانتقال (Crossfade Jump) — `scripts/render_video.py:899,905`:**
   - قبل نهاية المشهد الحالي بنصف مدة الانتقال (`half_trans`) يُرندر المشهد التالي بزمن `max(0.0, t - (cur["end"] - half_trans))`، لكن فور عبور `cur["end"]` يعود الزمن المحلي للمشهد التالي إلى `t - cur["start"]` أي يقفز للخلف بمقدار `half_trans` (`0.375` ثانية)، ما يسبب ارتجافًا خفيفًا في منتصف الانتقال.
   - في سطر 905، يُجمَّد المشهد السابق عند `min(prv["dur"], t - prv["start"])` خلال النصف الثاني من الانتقال.
2. **`channel.watermark_enabled` غير موصول — `scene_config.json:6`:**
   - القيمة `true` لكن `render_video.py` لا يقرأ هذا المفتاح ولا يرسم علامة مائية منفصلة (الاكتفاء بشارة «حكايات النور» داخل تخطيط المشهدين 1 و2 وخاتمة المشهد 3).
3. **مسارات مخرجات `output/` ثابتة — `scripts/render_video.py:873,969` و`scripts/verify_video.py:62,126,151`:**
   - خيار `--config` يحترم `video.output_path` للفيديو فقط، بينما `keyframe_scene*.png` و`contact_sheet.png` و`qa_report.json` و`render_metrics.json` تبقى مكتوبة دائمًا داخل `root / "output"`.
4. **آثار جانبية وقت الاستيراد — `scripts/render_video.py:34,46`:**
   - `_bootstrap_fontconfig(ROOT)` تكتب ملفًا في `/tmp` وتعدّل `os.environ["FONTCONFIG_FILE"]` عند مجرد `import`، كما يُعدَّل `sys.path` على مستوى الوحدة. يجب نقلهما داخل دالة التشغيل.
5. **إدارة عملية `ffmpeg` — `scripts/render_video.py:865-945`:**
   - ينقص `try...finally` لإنهاء/انتظار `proc` عند حدوث أي استثناء داخل حلقة الإطارات، ولا يتم التقاط `stderr` ولا التعامل مع `BrokenPipeError`.
6. **تقرير خطوط غير صادق عند غياب `fontTools` — `scripts/verify_video.py:37-39`:**
   - عند عدم تثبيت `fontTools` يعيد السكريبت `"Verified visually + via bundled fonts.conf"` كقيمة ثابتة بدل تسجيل الحالة `skipped` أو إرجاع تحذير. في CI يجب ألا يعطي نجاحًا وهميًا.
7. **حساب توقيت اللقطات للمشاهد القصيرة — `scripts/verify_video.py:122-125`:**
   - `min(s["end_sec"] - 0.85, ...)` قد ينتج طابعًا زمنيًا سالبًا إذا كانت مدة المشهد أقصر من `0.85` ثانية.
8. **`audio_gen.py:164`:** يتجاهل `--config` عند التشغيل المباشر ويبقى مرتبطًا بـ `root / "scene_config.json"`.
9. **توافق CI (GitHub Actions):**
   - `.github/workflows/main.yml` و`.github/workflows/tests-branch.yml` يثبّتان `ffmpeg` وحزم `pip` فقط، ولا يثبّتان `libpango-1.0-0`, `libpangocairo-1.0-0`, `gir1.2-pango-1.0`, `gir1.2-pangocairo-1.0`, `python3-cairo`, `python3-gi`, `python3-gi-cairo`, `numpy`.
   - `scripts/run_pipeline.sh:6` يفترض `/usr/bin/python3` بينما CI يستخدم Python `3.11` عبر `actions/setup-python@v5`.
10. **الخطوط مقارنةً بالريبو:**
    - `fonts/Amiri-Bold.ttf` الموجود على `main` حجمه `413480` بايت (`SHA-256: cfccb794268e7d573d857e6d6a67f89cf8a053e8ffd85dfa0c8ec1bb36fc4827`)، ومختلف عن `Amiri-Bold.ttf` في M-093 (`601600` بايت، `18494de3a9219338d20108013b96217a4ad991fc232293f031d4741cc26f7d8c`).
    - `fonts/Amiri-Regular.ttf` الموجود على `main` حجمه `431116` بايت (`SHA-256: ab391c4147d054c48976e98322ad0eefe1427aa0e0502a12a4c75d80a70cfcd7`)، ومختلف عن `Amiri-Regular.ttf` في M-093 (`627240` بايت، `316c56966b5ceb7ccd7f6fc490b3c3b31033523cfabd3d591395642c4b86ea62`).
    - القرار في توحيد/ترقية `Amiri` يُترك لـ **Instinct** حتى لا تتأثر مسارات القرآن أو الأذكار القائمة.
    - خطوط `NotoKufiArabic` (`2.102`) و`NotoSansArabic` (`2.005`) موقعة رقميًا من Google LLC وغير موجودة حاليًا في `fonts/`.
11. **دقة الخلفيات:** الصور الثلاث أبعادها الفعلية `756×1344` وتُكبّر (upscale) إلى `1210×2150` ثم تُقص إلى `1080×1920`. مناسبة كعينة، لكن يُفضَّل استخدام صور بدقة `1080×1920` على الأقل للإنتاج إن توفرت.

---

### 6) التوصية وخطة الدمج المقترحة على `antigravity/work` (بانتظار موافقة صاحب المشروع / Instinct)

**يُنصح بقبوله مع التعديل (لا يُدمج كملف zip كما هو):**
- **مقبول بعد التنظيف والإصلاح:** محرك الرندر (`PangoCairo + HarfBuzz` + التخطيطات والانتقالات والغبار الضوئي) وأداة QA (`verify_video.py`) وقالب `fonts.conf.template` وخطوط `NotoKufiArabic` و`NotoSansArabic` (وإعادة استخدام/مراجعة `Amiri`).
- **مرفوض من الدمج:** `scripts/audio_gen.py` بصيغته الموسيقية الحالية، وملفات الإخراج الثنائية الكبيرة (`hikayat_al_nour_sample.mp4`, `ambient_soundscape.wav`, `keyframe_*.png`, `contact_sheet.png`).

**إعلان الملفات المقترحة للدفعة القادمة (لم تُنشأ بعد — بانتظار موافقة صاحب المشروع على إضافة ملفات كود بجانب `antigravity.md` وتأكيد Instinct):**
1. `autovideo/media/motion_renderer.py` — نسخة منظفة ومُصلَّحة (إصلاح قفزة الانتقال، `TemporaryDirectory` لـ fontconfig، تحقق احتواء المسار، إزالة آثار `import`، `try/finally` لـ `ffmpeg`، وربط `watermark_enabled`).
2. `autovideo/media/motion_qa.py` — نسخة منظفة ومُصلَّحة (`skipped` صريح عند غياب `fontTools`، حماية المشاهد القصيرة من طوابع زمنية سالبة، ومجلد إخراج ديناميكي).
3. `assets/hikayat_al_nour/fonts.conf.template` + خطوط `NotoKufiArabic` و`NotoSansArabic` (بدون المساس بـ `fonts/Amiri-*.ttf` إلا بقرار Instinct).
4. `tests/test_motion_renderer.py` — اختبارات لا تعتمد على `cairo`/`gi` وتغطي المسارات والتوقيت ومنع الاسم القديم ورفض مسار الموسيقى.

- **حالة الدمج:** لا يوجد أي طلب دمج إلى `main` الآن؛ الخطوة التالية `T-078` عند **Instinct** لمراجعة التقرير وإقرار الملفات المعلنة أعلاه أو تعديل نطاقها.
- **ملاحظة حول مواعيد النشر:** لاحظت في `M-091`/`M-092` أن تأمين النشر وتوثيق جاهزية المواعيد العاجلة له الأولوية القصوى؛ هذا العمل معزول تمامًا على `antigravity/work` ولا يعطّل أو يمس أي مسار نشر.
