#!/data/data/com.termux/files/usr/bin/bash
cd "$HOME/autovideo" || exit 1
LOG=log.txt
if [ -f "$LOG" ] && [ "$(stat -c %s "$LOG")" -gt 5242880 ]; then mv -f "$LOG" "$LOG.1"; fi
command -v termux-wake-lock >/dev/null 2>&1 && termux-wake-lock
echo "=== $(date) ===" >> "$LOG"
python -u auto_video_candidate.py >> "$LOG" 2>&1
rc=$?
exit $rc
