"""المصدر الوحيد للمواعيد: config/schedules.json.

الملفات القديمة (adhkar_schedule.json، quote_schedule.json، quran_schedule.json،
schedule.json) كانت كل واحدة بتقول معاد من دماغها، والـWorker على كلاودفلير
بيقول معاد تالت. من هنا ورايح المعاد بيتكتب في مكان واحد، والملفات القديمة
بتتولد منه:

    python -m autovideo.schedules --write-legacy   # يكتب الملفات القديمة من المصدر
    python -m autovideo.schedules --check          # يطبع أي ملف اختلف عن المصدر

الاختبار في tests/test_schedules_single_source.py بيفشل لو حاجة اختلفت، فالملفات
القديمة بقت نسخة مش مصدر. المواعيد نفسها مااتغيرتش في النقل ده: النقل حرفي.
"""
import json
import os
import sys

from autovideo import config

PATH = os.path.join(config.BASE, "config", "schedules.json")


def load(path=None):
    with open(path or PATH, encoding="utf-8") as f:
        return json.load(f)


def slots(kind, path=None):
    """سلوتات نوع واحد (adhkar/quotes/quran/video) من المصدر."""
    return load(path)["slots"][kind]


def legacy_json(kind, path=None):
    """الملف القديم بالشكل اللي الكود القديم بيقراه: نسخة من المصدر بالحرف."""
    return json.loads(json.dumps(slots(kind, path)))


def legacy_paths(path=None):
    return load(path)["legacy_files"]


def drift(path=None):
    """[(kind, file)] لكل ملف قديم مختلف عن المصدر."""
    root = os.path.dirname(os.path.abspath(path or PATH))
    root = os.path.dirname(root)
    bad = []
    for kind, name in legacy_paths(path).items():
        full = os.path.join(root, name)
        try:
            with open(full, encoding="utf-8") as f:
                have = json.load(f)
        except Exception:
            bad.append((kind, name))
            continue
        if have != legacy_json(kind, path):
            bad.append((kind, name))
    return bad


def write_legacy(path=None):
    """يكتب الملفات القديمة من المصدر. بيرجع القايمة اللي اتكتبت."""
    root = os.path.dirname(os.path.dirname(os.path.abspath(path or PATH)))
    written = []
    for kind, name in legacy_paths(path).items():
        full = os.path.join(root, name)
        with open(full, "w", encoding="utf-8") as f:
            json.dump(legacy_json(kind, path), f, ensure_ascii=False, indent=2)
            f.write("\n")
        written.append(name)
    return written


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if "--write-legacy" in a:
        for name in write_legacy():
            print("wrote", name)
        return 0
    bad = drift()
    if "--check" in a:
        if bad:
            print("SCHEDULE DRIFT:", ", ".join("%s -> %s" % b for b in bad))
            return 1
        print("schedules: single source is in sync")
        return 0
    print(json.dumps(load(), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
