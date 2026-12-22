"""جدول القرآن: عدد آيات كل سورة، موضع الدور، وقراءة الجدولة وحفظها."""
import json
import os

from autovideo import config

CFG = os.path.join(config.BASE, "quran_schedule.json")

AYAT = [int(x) for x in """7 286 200 176 120 165 206 75 129 109 123 111 43 52 99 128 111 110 98 135 112 78 118 64
77 227 93 88 69 60 34 30 73 54 45 83 182 88 75 85 54 53 89 59 37 35 38 29 18 45 60 49 62 55 78 96 29 22 24 13 14 11 11 18
12 12 30 52 52 44 28 28 20 56 40 31 50 40 46 42 29 19 36 25 22 17 19 26 30 20 15 21 11 8 8 19 5 8 8 11 11 8 3 9 5 4 7 3 6
3 5 4 5 6""".split()]


def next_position(surah, ayah, count):
    """(من، إلى، السورة الجاية، الآية الجاية)"""
    total = AYAT[surah - 1]
    ayah = ayah if 1 <= ayah <= total else 1
    end = min(total, ayah + count - 1)
    if end == total:
        return ayah, end, surah % 114 + 1, 1
    return ayah, end, surah, end + 1


def load(path=None):
    with open(path or CFG, encoding="utf-8") as f:
        return json.load(f)


def save(cfg, path=None):
    with open(path or CFG, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False)


def slot_minutes(cfg, weekday, slot_env=None):
    """دقايق الموعد: من اليوم في الجدولة، وإلا من الإعداد العام. slot_env = AV_QSLOT."""
    day = (cfg.get("days") or {}).get(str(weekday)) or {}
    mins = float(day.get("mins") or cfg.get("mins") or 0)
    return 2.0 if slot_env else mins
