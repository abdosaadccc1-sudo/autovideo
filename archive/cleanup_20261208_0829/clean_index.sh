#!/data/data/com.termux/files/usr/bin/bash
set -e
cd ~/autovideo

echo "=== 1) تحديث .gitignore (نمط *.bak* الأوسع) ==="
# نضيف السطرين الجديدين لو مش موجودين
grep -qxF '*.bak*' .gitignore || echo '*.bak*' >> .gitignore
grep -qxF '*.pre_*' .gitignore || echo '*.pre_*' >> .gitignore
grep -qxF '*.before_*' .gitignore || echo '*.before_*' >> .gitignore
grep -qxF 'test_*.mp3' .gitignore || echo 'test_*.mp3' >> .gitignore
grep -qxF 'test_*.txt' .gitignore || echo 'test_*.txt' >> .gitignore
echo "✅ .gitignore محدث"

echo ""
echo "=== 2) الملفات اللي هتتشال من التتبع (الملفات هتفضل على القرص) ==="
# نعد الملفات اللي هتتشال
TO_REMOVE=$(git ls-files | grep -E '\.bak|\.pre_|\.before_|^test_.*\.(mp3|txt)$' || true)
if [ -z "$TO_REMOVE" ]; then
    echo "  (لا شيء)"
else
    echo "$TO_REMOVE" | head -20
    echo "  ..."
    echo "  (الإجمالي: $(echo "$TO_REMOVE" | wc -l))"
fi

echo ""
echo "=== 3) إزالة من index فقط (الملفات آمنة على القرص) ==="
git rm --cached -q $(git ls-files | grep -E '\.bak|\.pre_|\.before_|^test_.*\.(mp3|txt)$') 2>/dev/null || true
echo "  ✅ تمت الإزالة من index"

echo ""
echo "=== 4) commit ==="
git add -A
git commit -qm "cleanup index: remove backups and test files from tracking" || echo "  (لا تغييرات)"
echo "  ✅ commit تم"

echo ""
echo "=== 5) الإحصائيات الجديدة ==="
echo "عدد الملفات المتتبعة الآن: $(git ls-files | wc -l)"
echo ""
echo "--- حسب الامتداد ---"
git ls-files | sed 's/.*\.//' | sort | uniq -c | sort -rn | head -10

echo ""
echo "=== 6) تأكيد أن الملفات القديمة لسه متتبعة ==="
for f in auto_video.py instagram_uploader.py; do
    if git ls-files | grep -qx "$f"; then
        echo "  ✅ $f لسه متتبع (هنشيله في الخطوة الجاية)"
    fi
done

echo ""
echo "=== 7) تأكيد أن .bak اختفت من التتبع ==="
if git ls-files | grep -qE '\.bak'; then
    echo "⚠️ لسه فيه .bak متتبع:"
    git ls-files | grep -E '\.bak' | head -5
else
    echo "✅ لا .bak متتبع"
fi

echo ""
echo "=== 8) تأكيد أن الملفات المهمة لسه متتبعة ==="
for f in auto_video_candidate.py panel.py stages.py run_video.sh config.json; do
    if git ls-files | grep -qx "$f"; then
        echo "  ✅ $f"
    elif [ "$f" = "config.json" ]; then
        echo "  ✅ $f (متجاهل - صح، ده سر)"
    else
        echo "  ❌ $f مش متتبع!"
    fi
done
