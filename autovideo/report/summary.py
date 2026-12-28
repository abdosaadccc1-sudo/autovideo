"""سطر ملخص التشغيل: سطر واحد بيقول نزل إيه على أنهي منصة، واللي فشل وليه.

بيتقرا من حاجات المستودع نفسها: `prep/<تاريخ>-<سلوت>.json` و`history.json`.
مفيش شبكة، ومفيش استثناء بيطلع: أي حاجة ناقصة بتظهر في السطر نفسه.

    python -m autovideo.report.summary                 # كل سلوتات النهاردة
    python -m autovideo.report.summary --date 2026-12-28 --slot video
"""
import argparse
import datetime as dt
import json
import os
import sys

ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir, os.pardir))
PREP_DIR = os.path.join(ROOT, "prep")
HISTORY = os.path.join(ROOT, "history.json")

ADHKAR = "adhkar_done.json"
QURAN = "quran_history.json"
NOT_AVAILABLE = "مش متاح"
NO_RUNS = "مفيش تشغيل النهاردة"

PLATFORMS = (("yt", "يوتيوب"), ("fb", "فيسبوك"), ("ig", "إنستجرام"), ("tt", "تيك توك"))
# أسماء المعرّفات في سجل التجهيز، بالترتيب اللي بنجرب بيه.
KEYS = {
    "yt": ("video_id", "yt_video_id", "youtube_id"),
    "fb": ("fb_video_id",),
    "ig": ("ig_media_id",),
    "tt": ("tt_video_id", "tiktok_video_id"),
}
EMPTY = "—"


def _read_json(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def today():
    """تاريخ النهاردة بتوقيت القاهرة، من غير مكتبة مناطق زمنية."""
    try:
        from zoneinfo import ZoneInfo
        return dt.datetime.now(ZoneInfo("Africa/Cairo")).strftime("%Y-%m-%d")
    except Exception:
        return dt.datetime.now().strftime("%Y-%m-%d")


def prep_record(date, slot):
    """سجل التجهيز للسلوت، أو None لو مش موجود/بايظ."""
    record = _read_json(os.path.join(PREP_DIR, "%s-%s.json" % (date, slot)))
    return record if isinstance(record, dict) else None


def history_rows():
    rows = _read_json(HISTORY)
    return rows if isinstance(rows, list) else []


def _platforms(record, rows):
    """{مفتاح المنصة: المعرّف} من سجل التجهيز، وأي منصة ناقصة بتتجاب من سطر التاريخ."""
    got = {}
    published = record.get("published") if isinstance(record, dict) else None
    if isinstance(published, dict):
        for key, _label in PLATFORMS:
            for name in KEYS[key]:
                value = published.get(name)
                if value and value is not True:
                    got[key] = str(value)
                    break
    title = str((record or {}).get("title") or "").strip()
    missing = [key for key, _label in PLATFORMS if key not in got]
    if missing and title:
        for row in reversed(rows):
            if not isinstance(row, dict):
                continue
            if str(row.get("title") or "").strip() != title:
                continue
            for key in missing:
                value = row.get(key)
                if value and value is not True:
                    got[key] = str(value)
            break
    return got


def problems(record):
    raw = (record or {}).get("problems") or []
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError:
            raw = [raw] if raw.strip() else []
    if not isinstance(raw, list):
        return [str(raw)]
    return [str(p) for p in raw if str(p).strip()]


def _source(name):
    """محتوى ملف مصدر، أو None لو الملف نفسه مش موجود."""
    return _read_json(os.path.join(ROOT, name))


def adhkar_line(date):
    """مواعيد الأذكار اللي خلصت في اليوم ده من adhkar_done.json."""
    data = _source(ADHKAR)
    if data is None:
        return "%s · adhkar · %s" % (date, NOT_AVAILABLE)
    rows = [(key, value) for key, value in data.items()
            if str(key).startswith(date + "|") and isinstance(value, dict)]
    if not rows:
        return "%s · adhkar · %s" % (date, NO_RUNS)
    ok = sum(1 for _key, value in rows if str(value.get("status")) == "success")
    last = max(str(key).split("|")[1] for key, _value in rows)
    return "%s · adhkar · %d مواعيد · نجح %d · آخر %s" % (date, len(rows), ok, last)


def quran_line(date):
    """مقاطع القرآن اللي نزلت في اليوم ده من quran_history.json."""
    data = _source(QURAN)
    if data is None:
        return "%s · quran · %s" % (date, NOT_AVAILABLE)
    rows = [row for row in data if isinstance(row, dict) and str(row.get("t") or "").startswith(date)]
    if not rows:
        return "%s · quran · %s" % (date, NO_RUNS)
    last = max(str(row.get("t")) for row in rows)[-5:]
    return "%s · quran · %d مقاطع · آخر %s" % (date, len(rows), last)


def quote_line(date, rows):
    """الاقتباسات المنشورة في اليوم ده من history.json."""
    today_rows = [row for row in rows
                  if isinstance(row, dict) and str(row.get("date") or "").startswith(date)
                  and str(row.get("type") or "") == "quote"]
    if not today_rows:
        return "%s · quote · %s" % (date, NO_RUNS)
    got = {}
    for row in today_rows:
        for key, _label in PLATFORMS:
            value = row.get(key)
            if key in got or value is None or value is False:
                continue
            text = str(value).strip()
            if not text or text in ("skipped", "false"):
                continue
            got[key] = "✓" if text in ("ok", "true") else text
    places = " / ".join("%s %s" % (label, got.get(key) or EMPTY) for key, label in PLATFORMS)
    return "%s · quote · %d · %s" % (date, len(today_rows), places)


def line_for(date, slot):
    """سطر واحد للسلوت. أي حاجة ناقصة بتظهر في السطر، مش استثناء."""
    if slot == "adhkar":
        return adhkar_line(date)
    if slot == "quran":
        return quran_line(date)
    if slot == "quote":
        return quote_line(date, history_rows())
    record = prep_record(date, slot)
    if record is None:
        return "%s · %s · مفيش سجل تجهيز" % (date, slot)
    when = str(record.get("publish_at") or date)
    title = str(record.get("title") or "").strip() or "بدون عنوان"
    status = str(record.get("status") or "؟")
    got = _platforms(record, history_rows())
    places = " / ".join("%s %s" % (label, got.get(key) or EMPTY) for key, label in PLATFORMS)
    found = problems(record)
    tail = "مشاكل: %d" % len(found) if found else "مفيش مشاكل"
    if found:
        tail += " (%s)" % found[0][:80]
    return "%s · %s · «%s» · %s · تجهيز: %s · %s" % (
        when, slot, title[:70], places, status, tail)


def summary(date=None, slots=None):
    date = date or today()
    slots = slots or ("video",)
    return [line_for(date, slot) for slot in slots]


def main(argv=None):
    parser = argparse.ArgumentParser(description="سطر ملخص التشغيل")
    parser.add_argument("--date", default=None, help="YYYY-MM-DD (افتراضي: النهاردة في القاهرة)")
    parser.add_argument("--slot", action="append", default=None,
                        help="video / adhkar / quran / quote (ممكن يتكرر)")
    args = parser.parse_args(argv)
    lines = summary(args.date, args.slot)
    for line in lines:
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
