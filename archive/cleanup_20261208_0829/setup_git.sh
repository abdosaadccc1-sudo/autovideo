#!/data/data/com.termux/files/usr/bin/bash
set -e
cd ~/autovideo

echo "=== 1) إنشاء .gitignore ==="
cat > .gitignore <<'EOF'
config.json
config.json.*
tiktok_token.json
new_secret.json
client_secret*.json
state.json
state.json.tmp
history.json
history.json.tmp
custom_settings.json
schedule.json
quran_schedule.json
key_expiry.json
tiktok.json
*.log
work/
__pycache__/
*.pyc
sfx/
fonts/
media_licenses/
adhkar_out/
stock_cache/
assets/
backup_*/
repair_backup_*/
.ig_patch_*/
.repair_test/
lab/
archive/
*.bak
*.bak.*
*.tmp
nohup.out
.DS_Store
EOF
echo "✅ .gitignore تم"

echo ""
echo "=== 2) git init ==="
if [ -d .git ]; then
    echo "  .git موجود بالفعل، تخطي"
else
    git init -q
    echo "  ✅ git init نجح"
fi
git config user.email "autovideo@local"
git config user.name "AutoVideo"
echo "  ✅ user config تم"

echo ""
echo "=== 3) git add + commit ==="
git add -A
git commit -qm "baseline before cleanup $(date +%Y%m%d_%H%M)" || echo "  (لا شيء ليُلتزم به)"
echo "  ✅ commit تم"

echo ""
echo "=== 4) وسم pre_cleanup ==="
TAG="pre_cleanup_$(date +%Y%m%d_%H%M)"
git tag "$TAG"
echo "  ✅ الوسم: $TAG"

echo ""
echo "=== 5) ملخص ==="
echo "--- آخر commit ---"
git log --oneline -1
echo ""
echo "--- عدد الملفات المتتبعة ---"
git ls-files | wc -l
echo ""
echo "--- حجم .git ---"
du -sh .git 2>/dev/null
echo ""
echo "--- تأكيد عدم وجود أسرار متتبعة ---"
if git ls-files | grep -qE '^(config\.json|tiktok_token\.json|new_secret\.json|client_secret.*\.json)$'; then
    echo "⚠️ خطر: سر متتبع!"
    git ls-files | grep -E '^(config\.json|tiktok_token\.json|new_secret\.json|client_secret.*\.json)$'
else
    echo "✅ لا أسرار متتبعة"
fi
