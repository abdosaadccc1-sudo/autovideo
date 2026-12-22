#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
python -u quote_auto.py >> quote.log 2>&1
