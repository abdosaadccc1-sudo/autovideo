#!/usr/bin/env python3
"""cleanup_old_files.py — ينقل سكربتات الترقيع والملفات الميتة من جذر المشروع
لمجلد _trash/cleanup_<تاريخ>، عشان مجلد المشروع يبقى فيه الملفات اللي بتشتغل بس.

مبيمسحش حاجة خالص. كل حاجة بتتنقل، وتقدر ترجّعها بنقلها تاني.

    python cleanup_old_files.py            # يشوف بس، من غير ما ينقل حاجة (dry run)
    python cleanup_old_files.py --apply    # ينقل فعلاً

لو ملف من القايمة لسه مستخدم في ملف تاني (فيه import ليه)، السكربت بيسيبه
ويطبع تحذير، عشان مايكسرش حاجة شغالة.
"""
import os
import re
import shutil
import sys
import time

BASE = os.path.dirname(os.path.abspath(__file__))
SELF = os.path.basename(os.path.abspath(__file__))

# سكربتات ترقيع اتشغلت مرة واحدة وخلصت (الكود بتاعها موجود بالفعل في الملفات)
PATCH_SCRIPTS = [
    "patch_ai_shots.py", "patch_audio_fix.py", "patch_cf.py", "patch_fb.py",
    "patch_log_tabs.py", "patch_main.py", "patch_merge_audio.py", "patch_notify.py",
    "patch_panel_errors_endpoint.py", "patch_panel_pathfix.py", "patch_panel_retry.py",
    "patch_panel_retry_post.py", "patch_panel_tests.py", "patch_panel_ui.py",
    "patch_retry_safety.py", "patch_shots_hf.py", "patch_strict.py", "patch_tt.py",
    "patch_uncertain.py", "patch_uploaders.py", "patch_writejson_fix.py",
    "patch_youtube.py",
]

APPLY_SCRIPTS = [
    "apply_ai_only.py", "apply_hold.py", "apply_mp3.py", "apply_qyt.py",
    "apply_variety.py", "apply_wipe.py", "apply_yt.py",
]

# كود ميت أو مكسور
DEAD_CODE = [
    # نظام إعادة محاولة موازي، محدش بينادي عليه
    "upload_pipeline.py",
    # قائمة تفاعلية بتنادي python auto_video.py، والملف ده مش موجود
    "switches.py",
    # سكربت إنقاذ مرة واحدة، فيه مسار ثابت و10 مشاهد بس
    "rescue_video.py",
    # اختبارات يدوية قديمة (الاختبارات الحقيقية في مجلد tests/)
    "test_cf.py", "test_shots_gen.py",
]

GROUPS = [
    ("سكربتات ترقيع (اتشغلت وخلصت)", PATCH_SCRIPTS),
    ("سكربتات تعديل (اتشغلت وخلصت)", APPLY_SCRIPTS),
    ("كود ميت أو مكسور", DEAD_CODE),
]

BACKUP_GLOBS = ("*.bak*", "*.restored.py")

SCAN_DIRS = (".", "av", "core", "tools", "tests")


def _py_files():
    out = []
    for d in SCAN_DIRS:
        full = os.path.join(BASE, d)
        if not os.path.isdir(full):
            continue
        for name in sorted(os.listdir(full)):
            if name.endswith(".py") and os.path.isfile(os.path.join(full, name)):
                out.append(os.path.join(full, name))
    return out


def _referenced(modname, sources):
    """بيرجع اسم الملف اللي فيه import للـ module ده، أو None."""
    pat = re.compile(r"^\s*(?:import\s+%s\b|from\s+%s\s+import\b)"
                     % (re.escape(modname), re.escape(modname)), re.M)
    for path in sources:
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                if pat.search(f.read()):
                    return os.path.basename(path)
        except OSError:
            continue
    return None


def main():
    apply_changes = "--apply" in sys.argv[1:]

    moving = []
    for title, names in GROUPS:
        for name in names:
            path = os.path.join(BASE, name)
            if os.path.isfile(path):
                moving.append((title, name))

    # ملفات النسخ الاحتياطي في الجذر
    for pattern in BACKUP_GLOBS:
        import glob
        for path in sorted(glob.glob(os.path.join(BASE, pattern))):
            if os.path.isfile(path):
                moving.append(("نسخ احتياطية قديمة", os.path.basename(path)))

    sources = [p for p in _py_files() if os.path.basename(p) != SELF]

    stamp = time.strftime("%Y%m%d_%H%M%S")
    dest = os.path.join(BASE, "_trash", "cleanup_" + stamp)

    print("مجلد المشروع: " + BASE)
    print("عدد الملفات اللي هتتنقل: %d" % len(moving))
    if not moving:
        print("مفيش حاجة تتنقل.")
        return 0

    moved, skipped = [], []
    for title, name in moving:
        src = os.path.join(BASE, name)
        mod = name[:-3] if name.endswith(".py") else None
        if mod:
            owner = _referenced(mod, sources)
            if owner:
                skipped.append((name, "لسه مستخدم في " + owner))
                continue
        print("  - %s  (%s)" % (name, title))
        if not apply_changes:
            continue
        os.makedirs(dest, exist_ok=True)
        target = os.path.join(dest, name)
        if os.path.exists(target):
            target = os.path.join(dest, name + "." + stamp)
        shutil.move(src, target)
        moved.append(name)

    print()
    for name, why in skipped:
        print("  ⏭  سيبته: %s — %s" % (name, why))

    if not apply_changes:
        print("\nدي معاينة بس. عشان تنقل فعلاً: python cleanup_old_files.py --apply")
        return 0

    print("\n✅ اتنقل %d ملف." % len(moved))
    if moved:
        print("مكانهم: " + dest)
        print("لو عايز ترجّع أي ملف: انقله من المجلد ده لمجلد المشروع تاني.")
    print("ملحوظة: المجلد ده جوه _trash، يعني مش جزء من المشروع.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
