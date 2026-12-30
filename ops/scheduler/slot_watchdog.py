#!/usr/bin/env python3
"""حارس السلوتات: بيكتشف سلوت معاده عدّى ومفيش له run، ويطلع خطة عمل.

المشكلة اللي بيمنعها: الـWorker بيبعت dispatch في المعاد، لكن ممكن دقيقة cron
تسقط من غير أي أثر — مفيش run، ومفيش issue، ومحدش يعرف غير بعد يوم أو أسبوع.
(حصل فعلاً ٢٩ ديسمبر ٢٠٢٦: سلوت ١٧:٠٠ مافيهوش أي run.)

الاستخدام من الوركفلو:

    gh api ".../actions/runs?per_page=100" > /tmp/runs.json
    python -m ops.scheduler.slot_watchdog --runs-file /tmp/runs.json \
        --now "$(date -u +%Y-%m-%dT%H:%M:%SZ)" --lookback 20 --json

بيطبع JSON فيه السلوتات اللي معادها عدّى في آخر `lookback` دقيقة وحالتها:
`ok` (فيه run في نافذة ±`tolerance` من المعاد) أو `dispatch` (مفيش، لازم
catch-up + issue).

الجدول بيتقرا من `config/schedules.json` → `worker.slots`، وهو نفس جدول
`ops/scheduler/worker.js` بالحرف.
"""
import argparse
import datetime as dt
import json
import os
import sys

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover - بايثون أقدم من 3.9
    ZoneInfo = None

CAIRO = "Africa/Cairo"
DEFAULT_SCHEDULE = os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))), "config", "schedules.json")


def _tz():
    if ZoneInfo is None:  # pragma: no cover
        return dt.timezone(dt.timedelta(hours=2))
    return ZoneInfo(CAIRO)


def load_slots(path=None):
    """جدول الـworker من config/schedules.json."""
    with open(path or DEFAULT_SCHEDULE, encoding="utf-8") as f:
        data = json.load(f)
    slots = (data.get("worker") or {}).get("slots") or []
    out = []
    for s in slots:
        out.append({"cairo": s["cairo"], "label": s.get("label", ""),
                    "workflow": s.get("workflow"), "inputs": s.get("inputs") or {}})
    return out


def _parse_hhmm(text):
    h, m = str(text).split(":")
    return int(h), int(m)


def slot_instant(cairo_hhmm, day, tz=None):
    """لحظة السلوت بتوقيت UTC من (HH:MM القاهرة، اليوم)."""
    tz = tz or _tz()
    h, m = _parse_hhmm(cairo_hhmm)
    local = dt.datetime(day.year, day.month, day.day, h, m, tzinfo=tz)
    return local.astimezone(dt.timezone.utc)


def parse_ts(text):
    """ISO 8601 من GitHub (…Z) إلى datetime واعي بـUTC."""
    return dt.datetime.fromisoformat(str(text).replace("Z", "+00:00")).astimezone(
        dt.timezone.utc)


def due_slots(slots, now, lookback_min=20):
    """السلوتات اللي معادها وقع في (now - lookback, now]."""
    start = now - dt.timedelta(minutes=lookback_min)
    out = []
    for s in slots:
        for day in {now.date(), (now - dt.timedelta(days=1)).date()}:
            instant = slot_instant(s["cairo"], day)
            if start < instant <= now:
                out.append(dict(s, instant=instant))
                break
    return out


ACTIVE_STATUSES = ("queued", "in_progress", "waiting", "requested", "pending")


def _same_workflow(run, workflow):
    """الـrun ده بتاع نفس الـworkflow؟ (بالـpath أو الاسم)"""
    if not workflow:
        return True
    path = str(run.get("path") or "")
    name = str(run.get("name") or "")
    return (path.endswith("/" + workflow) or path == workflow
            or name == workflow)


def has_run(instant, runs, tolerance_min=15, workflow=None):
    """السلوت اتبعت؟

    الفحص كله مقصور على **نفس الـworkflow** بتاع السلوت: الريبو فيه رنز شبه
    دايمة (تستات، state_commit، غيرها)، ولو أي run نشط في الريبو يتحسب
    «اتبعت» الحارس يفضل ساكت على طول.

    اتنين معايير مع بعض:
    - أي run **لسه شغال أو في الطابور** = اتبعت، مهما كان وقت إنشائه. ده اللي
      بيمنع إطلاق catch-up ورن أصلي لسه بيتنفّذ.
    - أو run اتعمل في نافذة ±tolerance من لحظة السلوت.

    (الـruns API مابيرجّعش inputs الـworkflow_dispatch، فمقارنة slot_at
    بالحرف مش ممكنة من القايمة؛ الشرطين دول بيغطّوا نفس الحالة.)
    """
    if workflow:
        runs = [r for r in runs if _same_workflow(r, workflow)]
    for r in runs:
        if str(r.get("status") or "") in ACTIVE_STATUSES:
            return True
    lo = instant - dt.timedelta(minutes=tolerance_min)
    hi = instant + dt.timedelta(minutes=tolerance_min)
    for r in runs:
        created = r.get("created_at")
        if not created:
            continue
        try:
            c = parse_ts(created)
        except ValueError:
            continue
        if lo <= c <= hi:
            return True
    return False


def issue_title(slot, instant, tz=None):
    """عنوان ثابت للـissue — بيمنع فتح issue/إطلاق تاني لنفس السلوت."""
    local = instant.astimezone(tz or _tz())
    return "سلوت %s %s ما اتبعتش" % (local.strftime("%Y-%m-%d"), slot["cairo"])


def _pipeline_of(slot):
    """اسم المسار زي ما بيتكتب في مفتاح السجل: adhkar / quran / quotes / carousel / video."""
    pipe = (slot.get("inputs") or {}).get("pipeline")
    if pipe:
        return str(pipe)
    return "video" if slot.get("workflow") == "main.yml" else ""


def published_in_history(slot, instant, history_rows, tz=None):
    """السلوت ده اتنشر فعلاً ومسجل في history.json؟ (يمنع catch-up لنشر حصل)

    المفتاح في السجل هو `kind@HH:MM` بالساعة المحلية للعملية، والـrunners
    بتشتغل بـUTC — فالمفتاح هنا بيتحسب من لحظة السلوت بـUTC مش بتوقيت القاهرة.
    (الدليل: history.json فيه `video@06:30` و`quran@04:30`، مش 08:30 و06:30.)
    """
    pipe = _pipeline_of(slot)
    if not pipe or not history_rows:
        return False
    # المفاتيح في السجل **مختلطة**: مسار الفيديو بيكتب بالساعة المحلية للعملية
    # (UTC على الـrunners: video@06:30 لسلوت 08:30 القاهرة)، ومسارات
    # pipelines (أذكار/حكم/قرآن) بتكتب بـAV_SLOT_AT = توقيت القاهرة
    # (adhkar@17:00). فبندوّر على المفتاحين مع بعض.
    utc = instant.astimezone(dt.timezone.utc)
    local = instant.astimezone(tz or _tz())
    keys = {"%s@%s" % (pipe, utc.strftime("%H:%M")),
            "%s@%s" % (pipe, local.strftime("%H:%M"))}
    days = {utc.strftime("%Y-%m-%d"), local.strftime("%Y-%m-%d")}
    for row in history_rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("kind") or "") not in keys:
            continue
        if str(row.get("date") or "")[:10] in days:
            return True
    return False


def catchup_inputs(slot, instant):
    """نفس اللي الـworker بيبعته: slot_at لـpipelines، وmode/publish_at لـmain."""
    inputs = dict(slot.get("inputs") or {})
    stamp = instant.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if slot.get("workflow") == "main.yml":
        inputs.setdefault("mode", "publish")
        inputs.setdefault("publish_at", stamp)
    else:
        inputs.setdefault("slot_at", stamp)
    return inputs


def plan(slots, now, runs, lookback_min=20, tolerance_min=15, tz=None,
         history_rows=None):
    out = []
    for s in due_slots(slots, now, lookback_min=lookback_min):
        ok = has_run(s["instant"], runs, tolerance_min=tolerance_min,
                     workflow=s.get("workflow"))
        published = published_in_history(s, s["instant"], history_rows or [], tz=tz)
        if ok:
            status = "ok"
        elif published:
            status = "published"      # اتنشر خلاص من مسار تاني: مفيش catch-up
        elif s.get("workflow") == "main.yml":
            # الفيديو: إشعار بس. النشر مش بيتعوّض أوتوماتيك من حارس.
            status = "notify"
        else:
            status = "dispatch"
        out.append({
            "cairo": s["cairo"],
            "label": s["label"],
            "workflow": s["workflow"],
            "inputs": catchup_inputs(s, s["instant"]),
            "instant": s["instant"].astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": status,
            "issue_title": issue_title(s, s["instant"], tz=tz),
        })
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="slot watchdog")
    ap.add_argument("--runs-file", required=True)
    ap.add_argument("--now", default="")
    ap.add_argument("--schedule", default="")
    ap.add_argument("--lookback", type=int, default=20)
    ap.add_argument("--tolerance", type=int, default=15)
    ap.add_argument("--history-file", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)

    with open(a.runs_file, encoding="utf-8") as f:
        data = json.load(f)
    runs = data.get("workflow_runs") if isinstance(data, dict) else data
    runs = runs or []
    history_rows = []
    if a.history_file and os.path.exists(a.history_file):
        try:
            with open(a.history_file, encoding="utf-8") as f:
                history_rows = json.load(f)
        except (OSError, ValueError):
            history_rows = []
    now = parse_ts(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    slots = load_slots(a.schedule or None)
    result = plan(slots, now, runs, lookback_min=a.lookback,
                  tolerance_min=a.tolerance, history_rows=history_rows)
    missing = [r for r in result if r["status"] in ("dispatch", "notify")]
    if a.json:
        print(json.dumps({"checked": len(result), "missing": missing,
                          "all": result}, ensure_ascii=False))
    else:
        for r in result:
            print("%s %s %s" % (r["status"], r["cairo"], r["issue_title"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
