"""سكربت جاهز في ملف ثابت: خطة بديلة لما كل الموديلات تفشل.

الترتيب زي ما هو: الموديل الأول (Gemini ثم OpenRouter) بيكتب. الملف ده
مايتقريش غير لما كل الموديلات تفشل ويطلع QuotaStop. ولو الملف مش موجود أو
مش على الشكل، السلوك القديم بالظبط: الخطأ بيطلع زي ما هو والتشغيل بيوقف بسبب
واضح في اللوج.

المسار الافتراضي: scripts/pending_script.json في جذر المشروع (وممكن يتغير من
الإعدادات بـpending_script). الحقول المطلوبة هي نفس الحقول اللي الموديل
بيرجّعها، عشان باقي الخط ميتغيرش:

    topic            (نص)  اسم الموضوع بالعربية
    title            (نص)  عنوان الفيديو
    scenes           (قايمة مش فاضية) وكل مشهد فيه:
        narration    (نص)  التعليق الصوتي
        image_prompt (نص)  وصف الصورة بالإنجليزي
    اختياري زي الموديل بالظبط: thumb_text, description, tags, hashtags,
    sources, chapters (chapter داخل المشهد), search_query, tts.
"""
import json
import os

from autovideo import config

DEFAULT_PATH = os.path.join("scripts", "pending_script.json")

# الحقول اللي باقي الخط بيقراها من غير بديل: من غيرها البناء بيفشل
REQUIRED_TOP = ("topic", "title")
REQUIRED_SCENE = ("narration", "image_prompt")


def path(cfg=None):
    """مسار الملف: من الإعدادات (pending_script) أو الافتراضي."""
    cfg = config.CFG if cfg is None else cfg
    p = str(cfg.get("pending_script") or "").strip() or DEFAULT_PATH
    return p if os.path.isabs(p) else os.path.join(config.BASE, p)


def check(data):
    """قايمة المشاكل في السكربت: فاضية معناها صالح."""
    if not isinstance(data, dict):
        return ["the file is not a JSON object"]
    problems = []
    for key in REQUIRED_TOP:
        if not isinstance(data.get(key), str) or not data.get(key).strip():
            problems.append("missing %r" % key)
    scenes = data.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return problems + ["'scenes' must be a non-empty list"]
    for n, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            problems.append("scene %d is not an object" % n)
            continue
        for key in REQUIRED_SCENE:
            if not isinstance(scene.get(key), str) or not scene.get(key).strip():
                problems.append("scene %d: missing %r" % (n, key))
    return problems


def load(cfg=None, log=print):
    """يقرا الملف ويرجّع السكربت لو صالح، وإلا None مع السبب في اللوج."""
    p = path(cfg)
    if not os.path.isfile(p):
        log("PENDING SCRIPT: %s not found - no ready script, the run stops as before"
            % p)
        return None
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        log("PENDING SCRIPT: %s could not be read (%r) - the run stops as before"
            % (p, e))
        return None
    problems = check(data)
    if problems:
        log("PENDING SCRIPT: %s is not usable (%s) - the run stops as before"
            % (p, "; ".join(problems[:5])))
        return None
    log("PENDING SCRIPT: using the ready script from %s (%d scenes, topic: %s)"
        % (p, len(data["scenes"]), data["topic"]))
    return data
