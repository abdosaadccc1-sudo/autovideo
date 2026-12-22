#!/data/data/com.termux/files/usr/bin/bash
# النسخة الذهبية: فحص الكود ← حذف النسخ القديمة (بتأكيدك) ← أرشيف ← git tag
cd ~/autovideo || exit 1
TS=$(date +%Y%m%d_%H%M)

echo "━━ 1) فحص الكود"
python audit.py || { echo "⛔ فيه ملاحظات. صلّحها الأول ثم أعد التشغيل."; exit 1; }

echo; echo "━━ 2) النسخ القديمة المرشّحة للحذف"
CAND=()
for p in backup_* *.before_* *.bak *.orig *~ p_*.py *.py.txt __pycache__ nohup.out; do
  [ -e "$p" ] && CAND+=("$PWD/$p")
done
for p in ~/autovideo_GOLDEN_*.tar.gz ~/autovideo_*/ /sdcard/Download/autovideo_GOLDEN_*.tar.gz \
         /sdcard/Download/panel*.py* /sdcard/Download/auto_video*.py* /sdcard/Download/stages*.py* \
         /sdcard/Download/install*.sh /sdcard/Download/setup_background*.sh /sdcard/Download/panel_ui*.txt; do
  [ -e "$p" ] && CAND+=("${p%/}")
done
if [ ${#CAND[@]} -eq 0 ]; then
  echo "مفيش نسخ قديمة ✅"
else
  du -sh "${CAND[@]}" 2>/dev/null
  echo "(مش هيتمس: config.json والتوكنات وstate.json وhistory.json وملفات القرآن والجدولة)"
  read -p "اكتب YES لحذف القائمة دي: " a
  if [ "$a" = "YES" ]; then rm -rf "${CAND[@]}"; echo "🗑️ اتحذفت"; else echo "تخطّيت الحذف"; fi
fi

echo; echo "━━ 3) git"
for s in config.json tiktok.json tiktok_token.json new_secret.json; do
  grep -qx "$s" .gitignore 2>/dev/null || echo "$s" >> .gitignore
done
grep -qxF 'مشروع اتوميشن 1.txt' .gitignore 2>/dev/null || echo 'مشروع اتوميشن 1.txt' >> .gitignore
git add -A >/dev/null 2>&1
git commit -qm "golden $TS: clean code" 2>/dev/null || echo "(مفيش تغييرات جديدة للـcommit)"
OLD=$(git tag -l 'golden*')
git tag "golden_$TS" && echo "🏷️ تاج جديد: golden_$TS"
if [ -n "$OLD" ]; then
  echo "تاجات ذهبية قديمة: $OLD"
  read -p "اكتب YES لحذفها (الأرشيفات القديمة بتتحذف مع الخطوة 2): " b
  [ "$b" = "YES" ] && git tag -d $OLD
fi

echo; echo "━━ 4) أرشيف"
mkdir -p ~/backups
tar czf ~/backups/autovideo_GOLDEN_${TS}_full.tar.gz --exclude=work --exclude=__pycache__ -C ~ autovideo
tar czf /sdcard/Download/autovideo_GOLDEN_${TS}.tar.gz --exclude=work --exclude=__pycache__ --exclude=.git \
    --exclude=config.json --exclude=tiktok_token.json --exclude=new_secret.json --exclude=tiktok.json --exclude=.env --exclude='مشروع اتوميشن*' -C ~ autovideo
ls -lh ~/backups/autovideo_GOLDEN_${TS}_full.tar.gz /sdcard/Download/autovideo_GOLDEN_${TS}.tar.gz
echo
echo "✅ النسخة الذهبية جاهزة: golden_$TS"
echo "   كاملة بالأسرار (خاصة): ~/backups/autovideo_GOLDEN_${TS}_full.tar.gz"
echo "   بدون أسرار (Download): /sdcard/Download/autovideo_GOLDEN_${TS}.tar.gz"
