#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
python -u quran_auto.py > quran.log 2>&1
