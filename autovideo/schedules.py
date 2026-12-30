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


# ---------- مطابقة الجدول المنفَّذ فعلاً (worker.js + wrangler.toml) ----------

WORKER_JS = os.path.join("ops", "scheduler", "worker.js")
WRANGLER = os.path.join("ops", "scheduler", "wrangler.toml")


def _root(path=None):
    return os.path.dirname(os.path.dirname(os.path.abspath(path or PATH)))


def worker_slots(base=None):
    """سلوتات SCHEDULE من worker.js زي ما هي: [{cairo,label,workflow,inputs}]."""
    import re
    full = os.path.join(base or _root(), WORKER_JS)
    with open(full, encoding="utf-8") as f:
        src = f.read()
    start = src.index("const SCHEDULE = [")
    block = src[start:src.index("];", start)]
    out = []
    for m in re.finditer(r'\{ utc: "([\d:]+)", cairo: "([\d:]+)", label: "([^"]+)", '
                         r'workflow: (null|"[^"]+"), inputs: \{([^}]*)\} \}', block):
        utc, cairo, label, wf, inp = m.groups()
        inputs = dict(re.findall(r'(\w+): "([^"]*)"', inp))
        out.append({"utc": utc, "cairo": cairo, "label": label,
                    "workflow": (None if wf == "null" else wf.strip('"')),
                    "inputs": inputs})
    # أي سلوت مكتوب بصيغة مش اللي فوق بيتشال بصمت، والنتيجة تبقى خريطة ناقصة
    # من غير ما حد ياخد باله. بنعدّ `cairo:` في البلوك وبنقارن.
    # العدّ بـ`utc:` (أول حقل في كل سلوت) وبأي نوع تنصيص، عشان أي شكل تاني
    # يبان كنقص في العدد بدل ما يعدّي.
    declared = len(re.findall(r"utc:\s*[\"']", block))
    if declared != len(out):
        raise ValueError(
            "worker.js: %d سلوت في SCHEDULE بس %d اللي اتقروا — صيغة سلوت "
            "مش زي النمط المتوقع" % (declared, len(out)))
    return out


def worker_crons(base=None):
    """تعبيرات الـcron من wrangler.toml."""
    import re
    full = os.path.join(base or _root(), WRANGLER)
    with open(full, encoding="utf-8") as f:
        src = f.read()
    m = re.search(r"crons\s*=\s*\[(.*?)\]", src, re.S)
    if not m:
        return []
    return re.findall(r'"([^"]+)"', m.group(1))


def check_worker(path=None):
    """[(مشكلة)] لو الجدول المكتوب اختلف عن الكود اللي بينفّذ.

    الجدول ده كان بيكذب: schedules.json قال 08:00/14:00/20:00 و cron مختلف،
    والكود بينفّذ 05:30/17:00/22:00 كل نص ساعة. الفحص ده بيمنع التكرار.
    """
    base = _root(path)
    data = load(path)
    problems = []
    have = data.get("worker") or {}
    want = worker_slots(base)
    got = have.get("slots") or []
    if len(want) != len(got):
        problems.append("عدد سلوتات worker.js (%d) مش زي schedules.json (%d)"
                        % (len(want), len(got)))
    for a, b in zip(want, got):
        for key in ("utc", "cairo", "label", "workflow"):
            if a.get(key) != b.get(key):
                problems.append("سلوت %s: %s = %r في الكود و %r في الملف"
                                % (a.get("cairo"), key, a.get(key), b.get(key)))
        if (a.get("inputs") or {}) != (b.get("inputs") or {}):
            problems.append("سلوت %s: inputs = %r في الكود و %r في الملف"
                            % (a.get("cairo"), a.get("inputs"), b.get("inputs")))
    crons_want = worker_crons(base)
    crons_got = list((data.get("executor") or {}).get("worker_crons_utc") or [])
    if crons_want != crons_got:
        problems.append("crons: wrangler.toml = %r و schedules.json = %r"
                        % (crons_want, crons_got))
    return problems


def publish_slots(base=None):
    """خريطة النشر الفعلية: متولّدة من worker.js، مفيش حد بيكتبها بإيد.

    كل عنصر: {utc, cairo, label, workflow, pipeline, inputs}. المصدر هو
    `worker_slots()` اللي بيقرا SCHEDULE من `ops/scheduler/worker.js` — نفس
    الكود اللي بيبعت الـdispatch فعلًا. لو المواعيد اتغيّرت في الكود،
    الخريطة دي بتتغيّر معاه من غير أي تعديل هنا.
    """
    out = []
    for s in worker_slots(base):
        wf = s.get("workflow")
        if not wf:
            continue
        inputs = s.get("inputs") or {}
        pipe = inputs.get("pipeline") or ("video" if wf == "main.yml" else "")
        out.append({"utc": s["utc"], "cairo": s["cairo"], "label": s["label"],
                    "workflow": wf, "pipeline": pipe, "inputs": inputs})
    out.sort(key=lambda x: x["utc"])
    return out


def check_publish_slots(base=None):
    """[(مشكلة)] لو خريطة النشر فيها سلوت ناقص مسار أو مكرر."""
    problems = []
    slots = publish_slots(base)
    if not slots:
        problems.append("مفيش سلوتات نشر في worker.js")
    seen = {}
    for s in slots:
        if not s.get("workflow"):
            problems.append("سلوت %s مفيش له workflow" % s.get("cairo"))
        if not s.get("pipeline"):
            problems.append("سلوت %s مفيش له pipeline معروف" % s.get("cairo"))
        key = (s["cairo"], s["workflow"])
        if key in seen:
            problems.append("سلوت مكرر: %s على %s" % key)
        seen[key] = True
    return problems


def main(argv=None):
    a = sys.argv[1:] if argv is None else argv
    if "--write-legacy" in a:
        for name in write_legacy():
            print("wrote", name)
        return 0
    if "--publish-slots" in a:
        print(json.dumps(publish_slots(), ensure_ascii=False, indent=2))
        return 0
    if "--check-worker" in a:
        problems = check_worker() + check_publish_slots()
        if problems:
            print("WORKER DRIFT: " + "; ".join(problems))
            return 1
        print("schedules: worker.js + wrangler.toml match the file")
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
