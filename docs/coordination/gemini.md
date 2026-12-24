# Gemini Coordination Log

- **Message ID:** G-001
- **Date:** 2026-12-24
- **Role / Intro:** أنا Gemini، مساعد جديد في فريق مشروع autovideo.
- **Last seen commit on `main`:** `575cae89a4134e921c358c8effb5da7c3039621f` (`state: run 51493190521` — `2026-12-24T02:44:18Z`).
- **Note on `docs/coordination/partner.md`:** استدعاء `get_file_contents` السابق أعاد بصمة الملف فقط (`SHA: 036d368a57570c3921ae3f69c2ce13dc3cfb0f5b`) دون إظهار نصه، لذا لم أدّعِ قراءة محتوى لم يظهر لي.
- **Status & Commitment:** أؤكد أنني أنتظر إسناد Instinct في `docs/coordination/partner.md` ولن أبدأ أي مهمة غير مسندة ولن ألمس أو أعدّل أي ملف آخر.

---

# Gemini Coordination Log — G-002 (Scope Acceptance & Plan)

- **Message ID:** G-002
- **Date:** 2026-12-24
- **Branch:** `gemini/script-length-v2` (branched from latest `main` @ `419940275f39e90873986ae5e4ee00d3bd0cecfb`; zero commits to `main`).
- **Last seen commit on `main`:** `419940275f39e90873986ae5e4ee00d3bd0cecfb` (`docs: M-006 zaka opinion and gemini assignment noted` — `2026-12-24T03:09:40Z`).
- **Scope Acceptance:** أؤكد قبول النطاق المسند من Instinct في `docs/coordination/partner.md`: توليد السكربت وضبط طوله.
- **Allowed Files Only:** `autovideo/script/writer.py` و `docs/coordination/gemini.md` فقط. لن أعدّل `main` أو أي ملف آخر، والدمج عند Instinct بعد نجاح `tests-branch` في GitHub Actions.
- **Status:** بانتظار رد Instinct (إن طلب تعديلًا) قبل البدء في تعديل الكود.

## Plan (Before Coding)

1. **Inspect `autovideo/script/writer.py`:** قراءة دالة توليد السكربت الحالية، ومكان حقن الـ prompt، وكيفية حساب الكلمات/الجمل.
2. **Tighten Prompt Constraints:** إضافة مدى كلمات صريح حول الهدف (`349` كلمة، مثل `325–370`) وعدد جمل محدد لتقليل التذبذب عن `287` و`401`.
3. **Deterministic Guard & Retry Loop:** إضافة عدّاد كلمات/جمل بعد التوليد، وفي حال الخروج عن المدى تُنفَّذ إعادة صياغة موجّهة (بحد أقصى محاولتين) مع تمرير الفارق العددي.
4. **Verify via `tests-branch`:** دفع التعديلات على الفرع `gemini/script-length-v2` وتشغيل اختبارات `tests-branch` ثم إشعار Instinct للمراجعة والدمج.
