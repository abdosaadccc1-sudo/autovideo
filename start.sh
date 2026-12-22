cd "$HOME/autovideo" || exit 1
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
if curl -s -o /dev/null --max-time 3 http://127.0.0.1:8767/; then
  echo "اللوحة شغالة بالفعل: http://127.0.0.1:8767"
else
  nohup python -u panel.py > panel.log 2>&1 &
  sleep 3
  if curl -s -o /dev/null --max-time 3 http://127.0.0.1:8767/; then
    echo "اللوحة اشتغلت: http://127.0.0.1:8767"
  else
    echo "اللوحة مردتش:"; tail -n 15 panel.log
  fi
fi
