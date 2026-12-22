#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
pgrep crond >/dev/null || crond
"$HOME/autovideo/start_panel.sh"
if ! curl -fsS --max-time 3 http://127.0.0.1:8768/ >/dev/null; then
  tmux has-session -t pro 2>/dev/null || tmux new -d -s pro "cd ~/autovideo && while true; do python pro.py; sleep 10; done"
fi
