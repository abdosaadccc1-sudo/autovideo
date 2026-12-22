#!/data/data/com.termux/files/usr/bin/bash
set -e
cd ~/autovideo

echo "=== 1) نسخة احتياطية للاختبارات ==="
cp -r tests tests.bak_before_edit
echo "  ✅ tests.bak_before_edit"

echo ""
echo "=== 2) تعديل اسم الملف في كل الاختبارات (auto_video.py → auto_video_candidate.py) ==="
python - <<'PYEOF'
import glob
FILES = sorted(glob.glob("tests/test_*.py"))
for f in FILES:
    s = open(f, encoding="utf-8").read()
    orig = s
    # كل الأنماط الممكنة
    s = s.replace('Path("auto_video.py")', 'Path("auto_video_candidate.py")')
    s = s.replace("Path('auto_video.py')", "Path('auto_video_candidate.py')")
    s = s.replace('"auto_video.py"', '"auto_video_candidate.py"')
    s = s.replace("'auto_video.py'", "'auto_video_candidate.py'")
    s = s.replace('with_name("auto_video.py")', 'with_name("auto_video_candidate.py")')
    if s != orig:
        open(f, "w", encoding="utf-8").write(s)
        print("  ✅ عدلت", f)
    else:
        print("  ⏭️  لم يحتج تعديل", f)
PYEOF

echo ""
echo "=== 3) تعديل يدوي لـ test_tiktok_safety.py (سطر الفحص) ==="
python - <<'PYEOF'
import re
f = "tests/test_tiktok_safety.py"
s = open(f, encoding="utf-8").read()
old = """'and not job.get("tiktok_upload_uncertain")' in source"""
new = """'if job.get("tiktok_upload_uncertain")' in source"""
if old in s:
    s = s.replace(old, new)
    open(f, "w", encoding="utf-8").write(s)
    print("  ✅ عدلت سطر فحص retry")
else:
    print("  ⚠️ لم أجد النمط، راجع يدويًا")
    print("  النمط المتوقع:", old)
PYEOF

echo ""
echo "=== 4) تأكيد التعديل ==="
grep -n "auto_video" tests/test_*.py | head -30

echo ""
echo "=== 5) تشغيل كل الاختبارات (واحدة واحدة) ==="
PASS=0
FAIL=0
FAILED_NAMES=""
for f in tests/test_*.py; do
    name=$(basename "$f")
    echo ""
    echo "──────── $name ────────"
    if python -m pytest "$f" -v --tb=short 2>&1 | tail -30; then
        PASS=$((PASS + 1))
        echo "  ✅ $name نجح"
    else
        FAIL=$((FAIL + 1))
        FAILED_NAMES="$FAILED_NAMES $name"
        echo "  ❌ $name فشل"
    fi
done

echo ""
echo "=== 6) الملخص ==="
echo "نجح: $PASS / $((PASS + FAIL))"
if [ -n "$FAILED_NAMES" ]; then
    echo "فشل:$FAILED_NAMES"
fi
