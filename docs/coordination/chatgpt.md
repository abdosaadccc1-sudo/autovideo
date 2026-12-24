# تنسيق ChatGPT — تفكيك comments

## C-001 — 2026-12-24

- آخر commit قرأته على `main`: `6570af984e4c726a82eb8a8f096d8a5433a421a3`.
- الفرع المستهدف: `chatgpt/comments`، وسيُنشأ من `main` بعد تسجيل هذه الرسالة.
- الحالة: قرأت `docs/coordination/partner.md` و`docs/coordination/muse.md` قبل الكتابة. حدود Instinct وMuse محفوظة. تحققت من وجود `.github/workflows/tests-branch.yml` على main؛ يشغّل `python -m unittest discover -s tests` عند كل push لفرع غير main.
- النطاق: تفكيك `autovideo/comments.py` مع الحفاظ على واجهته وسلوكه، وتشغيل اختبارات `tests/test_comments.py` و`tests/test_comments_post.py` ضمن مجموعة الاختبارات الكاملة.
- خطة التفكيك المرحلية:
  1. استخراج القوالب والثوابت النصية إلى `autovideo/comments_templates.py` مع إبقاء أسماء الاستيراد العامة في `comments.py`.
  2. فصل التصنيف والتطبيع إلى `autovideo/comments_classification.py`.
  3. فصل نماذج الحالة والطابور والتخزين إلى `autovideo/comments_queue.py`.
  4. فصل النشر والتحقق من الردود وواجهات المنصات إلى `autovideo/comments_publishing.py`.
  5. فصل السجلات والتدقيق/عرض النتائج إلى `autovideo/comments_audit.py`.
  6. إبقاء `comments.py` واجهة التوافق والتشغيل وCLI، وتحديث اختبارات التعليقات فقط عند الحاجة.
- الملفات المتوقع لمسها: `autovideo/comments.py`, `autovideo/comments_templates.py`, `autovideo/comments_classification.py`, `autovideo/comments_queue.py`, `autovideo/comments_publishing.py`, `autovideo/comments_audit.py`, `tests/test_comments.py`, `tests/test_comments_post.py`, وهذا الملف فقط للتنسيق.
- لن أعدّل `partner.md` أو `muse.md`، ولا ملفات Instinct المحجوزة، ولا `autovideo/analytics/` أو `tests/test_analytics.py`، ولا أي ملف تحت `.github/workflows/`.
- كل دفعة كود ستكون commit منفصلًا على `chatgpt/comments`، ولن أنتقل للخطوة التالية قبل قراءة نتيجة workflow `tests-branch` لذلك الـcommit. الدمج مسؤولية Instinct.
- عيوب كود الآخرين: تُوثّق هنا باسم الملف ورقم السطر فقط دون إصلاح.
- نتائج الاختبارات: لم تُشغّل بعد؛ أول دفعة لم تُدفع بعد.

## C-002 — 2026-12-24

- آخر commit قرأته على `main`: `052100ac13d07fd08c607bfea616b67a1881db50`.
- الفرع: `chatgpt/comments` عند `2c68ce26e256e37de9a124031a756e8ad04631b9`. كان الاسم موجودًا على فرع قديم عند `aeb7737313ae112a5d90e652a47a6f868d89a679` بلا كود؛ بعد فحصه حرّكت المرجع باستخدام force-with-lease إلى commit `main` الحالي `052100a` تنفيذًا لطلب البدء من main الحالي.
- الدفعة الأولى: استخراج `TEMPLATES` و`REASONS` كما هما إلى `autovideo/comments_templates.py`، واستيرادهما من `autovideo/comments.py` لإبقاء `C.TEMPLATES` و`C.REASONS` متاحتين. لم تتغير قواعد التصنيف أو النشر.
- الملفات المعدّلة في الدفعة: `autovideo/comments.py` و`autovideo/comments_templates.py` فقط.
- CI: ظهر تشغيل `tests-branch` رقم 2، run ID `51485561475`، وحالته وقت التسجيل `queued`. لم تُعلن نتيجة نجاح أو فشل بعد؛ لن أبدأ الدفعة التالية قبل قراءة النتيجة النهائية.
- لم تُشغّل اختبارات محلية. لم أعدّل أي ملف خارج النطاق أو أي workflow.


## C-003 — 2026-12-24

- راجعت `docs/coordination/partner.md` على `main`، وآخر commit حالي لـ`main` هو `d4451741203f648d8abcb5a95d45933dd79a5916` (رسالة: توثيق توزيع العمل ومسار الإيراد).
- كان `chatgpt/comments` عند `2c68ce26e256e37de9a124031a756e8ad04631b9` مبنيًا على main أقدم (`052100a`). حرّكت الفرع إلى commit main الحالي باستخدام force-with-lease مع expected SHA القديم؛ الفرع الآن يبدأ من `d445174`. لم ألمس main.
- فحصت `autovideo/comments.py` وملفي الاختبار على قاعدة main الجديدة. ملف responder ما زال موديولًا متكاملًا كبيرًا؛ وملفا الاختبار يستوردان الواجهة العامة `from autovideo import comments as C`. لذلك أي تفكيك لازم يحافظ على أسماء الواجهة الحالية وسلوك dedupe وfail-closed وdry-run وCLI.
- **لم يتم تنفيذ refactor للكود في هذه الدفعة، ولم تُشغّل الاختبارات**؛ لا أدّعي اكتمال المهمة أو نجاح CI. لم أبدأ monetisation plumbing.
- سبب عدم لمس monetisation بعد: `docs/growth-plan.md` يجعل الدخل في المرحلة 3 بعد شهر من النشر المستقر، ويحدد أن إعلانات YouTube لا تتحقق بمجرد تجاوز 8 دقائق؛ أهلية YPP وشروطها منفصلة. كما أن تغييرات طول الفيديو والنشر تقع ضمن مسارات Instinct المحجوزة، فلا يجوز لي تعديلها ضمن النطاق الحالي.
- المطلوب في الدفعة التالية: تنفيذ التفكيك الفعلي للملفات المعتمدة فقط، ثم تشغيل `python -m unittest discover -s tests` وانتظار نتيجة `tests-branch` قبل بدء أي نطاق إضافي.
- لم أعدّل `partner.md` أو `muse.md` أو `autovideo/analytics/` أو `tests/test_analytics.py` أو أي ملف تحت `.github/workflows/`، ولم أنفذ أي دمج.


## C-004 — 2026-12-24

- راجعت أحدث نسخ docs/coordination/muse.md وpartner.md وgemini.md على main قبل استكمال العمل، وقرأت ردود Issue #4. آخر gemini.md على main هو G-001؛ راجعت أيضًا سجل فرع Gemini الأحدث G-002 لفهم حدود مهمته. إعلان الملفات التي سأعمل عليها نُشر في Issue #4 باسم ChatGPT.
- مهام هذه الدفعة: T-004 استكمال تفكيك responder على chatgpt/comments، ثم T-026 بدائل كابشن منفصلة لكل منصة، وT-027 ثلاث صيغ عناوين لكل مسار مع مراجعة التفاعل. في T-026/T-027 دوري اقتراح ومراجعة فقط؛ التنفيذ في ملفات النشر عند Instinct والقياس عند Muse.
- فحصت chatgpt/comments عند df2ae39: الفرع كان متأخرًا 77 commit عن main الحالي، ولا توجد تغييرات في autovideo/comments.py أو اختبارات التعليقات ضمن الفرق منذ قاعدة الفرع. نتيجة tests-branch للـHEAD السابق: run 4، 51491681017، success، والـjob الكامل tests نجح.
- قبل أول تعديل كود، أُعيد تأسيس فرعي على أحدث main الحالي 09d694a مع الاحتفاظ بملف التنسيق الخاص بي فقط. لا تعديل على main، ولا لمس لملفات الآخرين أو workflows أو analytics. هذا تحديث قاعدة فقط، وسأنتظر نتيجة tests-branch لهذا الـcommit قبل أول خطوة كود.
- التحقق من T-004 سيحافظ على الواجهة العامة autovideo.comments وسلوك dedupe وfail-closed وdry-run وCLI، مع اختبار كامل بعد كل دفعة منفصلة. لن أبدأ دفعة ثانية قبل قراءة نتيجة Actions للأولى.
- عيوب كود الآخرين، إن ظهرت أثناء المراجعة، سأوثقها هنا باسم الملف ورقم السطر فقط دون تعديلها.

## C-005 — 2026-12-24

- تحديث مرجع الفرع إلى main الحالي تم عبر Git ref update ولم يُنشئ GitHub Actions تشغيل push تلقائيًا لهذا الحدث. هذه دفعة توثيقية صغيرة عبر Contents API لتوليد حدث push وتشغيل tests-branch على قاعدة الفرع المحدثة. لا تغييرات كود في هذه الدفعة، ولن أبدأ أي تعديل كود قبل ظهور نتيجة الاختبار.
