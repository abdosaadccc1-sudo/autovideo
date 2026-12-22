#!/data/data/com.termux/files/usr/bin/bash
cd ~/autovideo
if pgrep -f "python -u panel.py" >/dev/null; then
  exit 0
fi
nohup python -u panel.py >> panel_run.log 2>&1 &
echo "🚀 تم تشغيل السيرفر في الخلفية بنجاح!"
echo "🔗 افتح المتصفح على: http://127.0.0.1:8767/"
