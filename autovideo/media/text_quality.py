"""فحوصات تقريرية لسلامة نص المشاهد قبل TTS.

هذه الوحدة لا تعدّل النص ولا تمنع البناء أو النشر. ترجع ملاحظات قابلة
للعرض/التسجيل فقط، وتتعامل بحذر مع النصوص الدينية فلا تعيد صياغتها.
"""
import re
import unicodedata


def _normalise_for_duplicate(value):
    """تطبيع محدود للمقارنة فقط؛ لا يُستخدم لاستبدال النص الأصلي."""
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = re.sub(r"[\u064B-\u065F\u0670\u0640]", "", value)
    value = re.sub(r"[إأآٱ]", "ا", value).replace("ى", "ي")
    value = re.sub(r"[^\w\u0600-\u06FF]+", " ", value, flags=re.UNICODE)
    return re.sub(r"\s+", " ", value).strip().casefold()


def inspect_scenes(scenes):
    """افحص قائمة المشاهد وأعد تقريرًا فقط دون تغيير أي قيمة.

    كل issue يحتوي على scene (ترقيم يبدأ من 1)، code، severity، message.
    """
    issues = []
    if not isinstance(scenes, list):
        return {
            "ok": False,
            "scene_count": 0,
            "issue_count": 1,
            "issues": [{
                "scene": None,
                "code": "invalid_scenes",
                "severity": "error",
                "message": "scenes must be a list",
            }],
        }

    seen = {}
    for index, scene in enumerate(scenes, 1):
        if not isinstance(scene, dict):
            issues.append({
                "scene": index, "code": "invalid_scene",
                "severity": "error", "message": "scene must be an object",
            })
            continue

        text = scene.get("narration")
        if not isinstance(text, str) or not text.strip():
            issues.append({
                "scene": index, "code": "empty_narration",
                "severity": "error", "message": "narration is empty",
            })
            continue

        if "\ufffd" in text:
            issues.append({
                "scene": index, "code": "replacement_character",
                "severity": "warning",
                "message": "text contains a Unicode replacement character",
            })

        if any(unicodedata.category(ch) == "Cc" and ch not in "\n\t\r"
               for ch in text):
            issues.append({
                "scene": index, "code": "control_character",
                "severity": "warning",
                "message": "text contains a non-printing control character",
            })

        if re.search(r"([،,.!?؟؛:])\\1{2,}", text):
            issues.append({
                "scene": index, "code": "repeated_punctuation",
                "severity": "warning",
                "message": "text contains a long repeated punctuation run",
            })

        key = _normalise_for_duplicate(text)
        if key and key in seen:
            issues.append({
                "scene": index, "code": "duplicate_narration",
                "severity": "warning",
                "message": "narration duplicates scene %d after comparison normalisation"
                           % seen[key],
            })
        elif key:
            seen[key] = index

    return {
        "ok": not any(x["severity"] == "error" for x in issues),
        "scene_count": len(scenes),
        "issue_count": len(issues),
        "issues": issues,
    }
