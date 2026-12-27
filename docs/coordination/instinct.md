# IN-001 — مسار القصص (الرسوم المتحركة) + دروس الدفع من غير توكن

## ١. مسار القصص بقى في main

- المصدر: الفرع `claude/stories` (محرك `autovideo/stories/` — scene.html + render/voice/compose/guard/episode/publish).
  كان موجود من ٢٥–٢٦ ديسمبر واتنشر بيه فيديو واحد على يوتيوب (`tMn218mUHgw`, «صاحب الجنتين», 3:22, 26 ديسمبر 18:36 UTC)،
  وبعدها وقف لأنه عمرو ما اتمرج على main ومفيش schedule على الفرع.
- اتمرّج على main في PR #26 (كوميت `981213f1`)، **إضافي بحت**: ٢٤ ملف جديد، مفيش أي ملف شغال اتعدّل.
- الووركفلو الجديد: `.github/workflows/stories.yml` — `workflow_dispatch` بس، **مفيش schedule**.
  المدخلات: `script` (اسم ملف من `samples/stories` بدون .md)، `fps`، `title_card`، `publish`، `privacy`.
- GSAP 3.13.0 متكومِت في جذر الريبو (`gsap-3.13.0.min.js`). الووركفلو **بيفشل بصوت عالي** لو الملف مش موجود،
  بدل ما يطلع فيديو من غير حركة الكلمات.

## ٢. درس الدفع: GITHUB_TOKEN مش بيقدر يكتب ملفات ووركفلو

`git push` من `apply-patch` بيرفض لو الـdiff فيه ملف تحت `.github/workflows/`:

```
! [remote rejected] HEAD -> <branch> (refusing to allow a GitHub App to create or
  update workflow `.github/workflows/x.yml` without `workflows` permission)
```

`permissions: contents: write` مش كفاية — صلاحية الـworkflows محجوزة لتوكن شخصي (PAT) أو جلسة مستخدم.
**الطريقة اللي اشتغلت:**
1. ملفات الكود (مش ووركفلو) → `apply-patch` بدفعات base64 أقل من 60000 حرف لكل دفعة.
2. أي ملف تحت `.github/workflows/` → محرر GitHub في المتصفح (جلسة المستخدم). بعد الدفع،
   **قارن الملف بالـraw وتأكد إنه مطابق بالبايت** — المحرر ممكن يقصّ الملفات الكبيرة.
3. `tools github` عند الوكلاء **قراءة بس** (repo/code/issues). مفيش push منه.

## ٣. حدود لازم تتحترم

- `main.yml`, `worker.js`, `build.py`, `desc.py`, `orchestrator.py`, `reel_video.py` — مسار الفيديو العادي،
  مش جزء من شغل القصص. أي تعديل فيهم لازم يتنسّق مع مالكهم.
- الفيديوهات العادية (صور سينمائية) مالهاش علاقة بمسار القصص. عبود قال: القصص رسوم متحركة،
  والعادية تفضل زي ما هي.
- **متبدّلش أي جدولة** غير بعد ما الحلقة الكاملة تنجح على Actions مرة كاملة. `worker.js` فيه اعتماد مهم:
  التجهيز (prep) بيدوّر على `workflow === "main.yml"` — لو موعد اتغيّر لـ`stories.yml` من غير ما
  تتعدّل الحالة دي، التجهيز بتاع ٢٢:٣٠ بيقف في صمت.

## ٤. الحالة عند آخر تحديث (٢٧ ديسمبر ٢٠٢٦، ٢٠:٣٠ القاهرة)

- مدموج على main، ومفيش schedule.
- أول تشغيل كامل على Actions: run `52152183563` (رندر حلقة «الأقرع والأبرص والأعمى»، publish=false).
- الحلقة الكاملة اترندرت محليًا: 4:43، 1080×1920 30fps، صوت `ar-AE-HamdanNeural`، بدون علامة مسودة.
