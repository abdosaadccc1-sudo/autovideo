#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
AV_QSLOT=1 python -u quran_auto.py > quran_slot.log 2>&1
