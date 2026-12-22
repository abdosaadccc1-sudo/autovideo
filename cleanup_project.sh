#!/data/data/com.termux/files/usr/bin/bash
# تنظيف آمن: بينقل (مش بيمسح) الملفات لمجلد archive/ ويقدر ترجعها.
# الاستخدام:
#   ./cleanup_project.sh            -> معاينة بس (مفيش أي تغيير)
#   ./cleanup_project.sh --apply    -> ينفّذ المستوى الأول (آمن)
#   ./cleanup_project.sh --apply --review  -> ينفّذ كمان المستوى التاني (راجع القايمة الأول)
cd "$(dirname "$0")" || exit 1

APPLY=0; REVIEW=0
for a in "$@"; do
  [ "$a" = "--apply" ] && APPLY=1
  [ "$a" = "--review" ] && REVIEW=1
done

TS=$(date +%Y%m%d_%H%M)
ARCH="archive/cleanup_$TS"

# المستوى 1: سكربتات إصلاح/ترقيع اشتغلت قبل كده ومفيش حد بيستوردها
TIER1=(
  fix_pending.py final_fix_sched.py integrate_quotes.py link_quote_history.py
  enhance_intro_sfx.py enhance_transitions.py clean_dead_code.py
  phase_a_move.sh phase_b_move.sh classify_py.sh clean_index.sh
  fix_tests.sh inspect_other.sh check_compat.sh check_tracked.sh setup_git.sh
)

# المستوى 2 (--review): مفيش مرجع ليها في الكود، اتأكد إنها مش في cron عندك
TIER2=(
  yt_analytics.py hf_video.py adhkar_video.py adhkar_cc0_video.py
  switches.py ui2_server.py
)

mv_to() {  # $1=dest dir, rest=files
  local dest="$1"; shift
  for f in "$@"; do
    [ -e "$f" ] || continue
    if [ $APPLY -eq 1 ]; then
      mkdir -p "$dest"; mv "$f" "$dest/" && echo "  نُقل: $f -> $dest/"
    else
      echo "  (معاينة) $f -> $dest/"
    fi
  done
}

echo "== المستوى 1: ترقيعات منتهية =="; mv_to "$ARCH" "${TIER1[@]}"
if [ $REVIEW -eq 1 ]; then
  echo "== المستوى 2: للمراجعة =="; mv_to "$ARCH/review" "${TIER2[@]}"
else
  echo "== المستوى 2 (متخطّى، شغّل --review): ${TIER2[*]}"
fi

echo "== مخلفات =="
for p in __pycache__ nohup.out *.bak* *.orig *~ *.py.txt; do
  for f in $p; do
    [ -e "$f" ] || continue
    if [ $APPLY -eq 1 ]; then mkdir -p "$ARCH/junk"; mv "$f" "$ARCH/junk/"; echo "  نُقل: $f"
    else echo "  (معاينة) $f"; fi
  done
done

[ $APPLY -eq 0 ] && echo && echo "ده كان معاينة بس. أضف --apply للتنفيذ."
[ $APPLY -eq 1 ] && echo && echo "تم. للتراجع: انقل الملفات من $ARCH/ لمكانها. وشغّل بعدها: bash run_tests_safe.sh"
