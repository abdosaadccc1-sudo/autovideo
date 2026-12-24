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
