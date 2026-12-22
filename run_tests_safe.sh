#!/data/data/com.termux/files/usr/bin/bash
# run_tests_safe.sh — يفصل بين فشل حقيقي و"مفيش اختبارات" (rc=5)
set -u
cd "$(dirname "$0")" || exit 2

if [ ! -d tests ]; then
    echo "❌ مجلد tests غير موجود"
    exit 2
fi

PASS=0; FAIL=0; SKIP=0; FAILED_FILES=()
shopt -s nullglob
files=(tests/test_*.py)
if [ ${#files[@]} -eq 0 ]; then
    echo "⚠️  مفيش ملفات tests/test_*.py"
    exit 0
fi

for f in "${files[@]}"; do
    name=$(basename "$f")
    echo "▶ $name"
    out=$(python -m pytest "$f" -q --no-header 2>&1)
    rc=$?
    case $rc in
        0) PASS=$((PASS+1)); echo "   ✅ pass" ;;
        5) SKIP=$((SKIP+1)); echo "   ⏭  no tests collected" ;;
        *) FAIL=$((FAIL+1)); FAILED_FILES+=("$name")
           echo "   ❌ fail (rc=$rc)"
           echo "$out" | tail -25 ;;
    esac
done

echo ""
echo "════════════════════════════════"
echo "✅ $PASS pass | ❌ $FAIL fail | ⏭ $SKIP skip"
if [ ${#FAILED_FILES[@]} -gt 0 ]; then
    echo "فشل: ${FAILED_FILES[*]}"
    exit 1
fi
exit 0
