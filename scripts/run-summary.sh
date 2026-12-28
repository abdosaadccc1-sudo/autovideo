#!/usr/bin/env bash
# سطر ملخص التشغيل: سطر لكل سلوت في ملخص التشغيل بتاع الـrun.
# بيتنادى من .github/workflows/run-summary.yml، ومش بيعتمد على أي سر.
set -eu

day=$(TZ=Africa/Cairo date +%F)
echo "## ملخص التشغيل $day" >> "$GITHUB_STEP_SUMMARY"
for slot in video adhkar quran quote; do
    python -m autovideo.report.summary --date "$day" --slot "$slot" | tee -a "$GITHUB_STEP_SUMMARY"
done
