#!/data/data/com.termux/files/usr/bin/bash
set -e
cd ~/autovideo

TS=$(date +%Y%m%d_%H%M)
SECRETS_DIR="$HOME/backups/secrets_$TS"

echo "=== 1) نسخة احتياطية للأسرار ==="
mkdir -p "$SECRETS_DIR"
for f in config.json state.json history.json custom_settings.json schedule.json quran_schedule.json key_expiry.json; do
    if [ -f "$f" ]; then
        cp -p "$f" "$SECRETS_DIR/" && echo "  ✅ $f"
    else
        echo "  ⚠️ $f غير موجود"
    fi
done
for f in tiktok_token.json tiktok.json new_secret.json; do
    if [ -f "$f" ]; then
        cp -p "$f" "$SECRETS_DIR/" && echo "  ✅ $f"
    fi
done
echo "  📁 المسار: $SECRETS_DIR"
du -sh "$SECRETS_DIR"

echo ""
echo "=== 2) توزيع الملفات المتتبعة ==="
echo "--- حسب الامتداد ---"
git ls-files | sed 's/.*\.//' | sort | uniq -c | sort -rn | head -15

echo ""
echo "--- حسب المجلد (TOP 15) ---"
git ls-files | sed 's|/[^/]*$||' | sed 's|^$|(root)|' | sort | uniq -c | sort -rn | head -15

echo ""
echo "=== 3) هل فيه ملفات .bak متتبعة؟ ==="
if git ls-files | grep -qE '\.bak'; then
    echo "⚠️ فيه ملفات .bak متتبعة:"
    git ls-files | grep -E '\.bak' | head -10
    echo "  (العدد الإجمالي: $(git ls-files | grep -cE '\.bak'))"
else
    echo "✅ لا ملفات .bak متتبعة"
fi

echo ""
echo "=== 4) هل فيه ملفات .py في الجذر؟ ==="
git ls-files | grep -E '^[^/]+\.py$' | head -30
echo "  (العدد: $(git ls-files | grep -cE '^[^/]+\.py$'))"

echo ""
echo "=== 5) تأكيد أن الملفات القديمة لسه موجودة ==="
git ls-files | grep -E '^(auto_video\.py|instagram_uploader\.py)$' || echo "(لا شيء)"

echo ""
echo "=== 6) تأكيد أن الملفات المهمة متتبعة ==="
for f in auto_video_candidate.py panel.py stages.py run_video.sh; do
    if git ls-files | grep -qx "$f"; then
        echo "  ✅ $f متتبع"
    else
        echo "  ❌ $f مش متتبع"
    fi
done
