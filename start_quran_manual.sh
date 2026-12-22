#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
mkdir -p work/quran_manual
URL="http://127.0.0.1:8769/"
if curl -fsS --max-time 2 "$URL" | grep -q "ضبط التلاوة"; then
  echo "الأداة تعمل بالفعل: $URL"
  exit 0
fi
nohup python -u quran_manual.py > work/quran_manual/panel.log 2>&1 &
sleep 2
if curl -fsS --max-time 5 "$URL" | grep -q "ضبط التلاوة"; then
  echo "افتح: $URL"
else
  echo "تعذر التحقق من صفحة الأداة. السجل:"
  tail -30 work/quran_manual/panel.log
  exit 1
fi
