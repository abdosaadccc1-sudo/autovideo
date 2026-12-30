"""حفظ state.json و history.json جوه الريبو بعد كل تشغيل على GitHub Actions.

كل تشغيل بيبدأ من نسخة نضيفة، فبدون الحفظ ده كل تشغيل بينسى المواضيع اللي
نشرها والمهمة اللي كانت شغالة، وده معناه نشر مكرر. الفشل هنا (race على الـpush،
شبكة، صلاحيات) بيتكتب في اللوج ومابيوقفش التشغيل: الفيديو اتنشر خلاص، وضياع
الحفظ مش سبب كافٍ لاعتبار التشغيل فاشل.

الملفات دي في .gitignore، فبنستخدم git add -f.
"""
import glob
import json
import os
import re
import shutil
import subprocess
import sys

from autovideo import config

FILES = ("state.json", "history.json", "pace_history.json",
         "upload_errors.jsonl", ".adhkar_state.json", "adhkar_done.json")

# history.json الكامل بيقعد على الجهاز (وبيبقى في history_full.json بعد الحفظ)،
# واللي بيتدفع للريبو نسخة مقلّمة: اللي منع التكرار والاستكمال محتاجه بس.
# الجسم الكامل للمهمة (نص كل مشهد، أوصاف، وسوم، كابشنات) وعشرات المسارات
# المحلية مش لازمة في الريبو، وبتخلي الملف نص ميجا.
HISTORY_KEEP = ("id", "date", "kind", "topic", "title", "type", "want",
                "yt", "fb", "tt", "ig", "ig_media_id",
                "video_id", "fb_video_id", "tiktok_id")

_PATH_RX = re.compile(r"^(?:/|[A-Za-z]:[\\/]|~/)")

# سطر سجله اختبار مش نشر: عنوانه بينتهي بـ" - None" ومفيش عليه أي معرّف منصة.
# دي مخلفات اختبارات الأذكار القديمة، اللي كانت بتكتب في history.json الحقيقي
# (اتصلحت في e1b316a). السطور دي مش نشر حقيقي، وبتتشال من النسخة المدفوعة.
_NONE_TAIL_RX = re.compile(r"\s+-\s+None\s*$")
_PLATFORM_KEYS = ("yt", "fb", "ig", "video_id", "fb_video_id", "ig_media_id",
                  "tiktok_id")


def is_test_leftover(row):
    """True لسطر مخلفات اختبار: عنوانه "… - None" ومفيش أي نشر حقيقي عليه."""
    if not isinstance(row, dict):
        return False
    if not _NONE_TAIL_RX.search(str(row.get("title") or "")):
        return False
    job = row.get("job") if isinstance(row.get("job"), dict) else {}
    for key in _PLATFORM_KEYS:
        if row.get(key) or job.get(key):
            return False
    return True


def drop_test_leftovers(rows, log=print):
    """يشيل مخلفات الاختبار من قائمة السجل ويرجع (النضيف، عدد اللي اتشال)."""
    clean, dropped = [], 0
    for row in rows if isinstance(rows, list) else []:
        if is_test_leftover(row):
            dropped += 1
            continue
        clean.append(row)
    if dropped:
        log("STATE COMMIT: شلت %d سطر مخلفات اختبار (عنوانه \"... - None\" "
            "ومفيش عليه أي معرّف نشر) - مش نشر حقيقي" % dropped)
    return clean, dropped


def trim_history(rows):
    """[{...}] بحقول المنع والاستكمال بس، من غير أي مسار محلي."""
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        keep = {}
        for k in HISTORY_KEEP:
            if k not in r:
                continue
            v = r[k]
            if isinstance(v, str):
                if _PATH_RX.match(v.strip()):
                    continue            # مسار محلي: مايتدفعش
                if len(v) > 300:
                    v = v[:300]
            keep[k] = v
        out.append(keep)
    return out


def trim_history_file(base, log=print):
    """يقلّم history.json في مكانه، وبيسيب النسخة الكاملة في history_full.json."""
    path = os.path.join(base, "history.json")
    if not os.path.exists(path):
        return 0
    try:
        with open(path, encoding="utf-8") as f:
            rows = json.load(f)
    except Exception as e:
        log("STATE COMMIT: history.json مقروش (%r) - هيتدفع زي ما هو" % (e,))
        return 0
    rows, _dropped = drop_test_leftovers(rows, log=log)
    trimmed = trim_history(rows)
    try:
        shutil.copyfile(path, os.path.join(base, "history_full.json"))
    except Exception as e:
        log("STATE COMMIT: مش قدرت أحفظ النسخة الكاملة محليًا (%r)" % (e,))
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(trimmed, f, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    except Exception as e:
        log("STATE COMMIT: تقليم history.json فشل (%r)" % (e,))
        return 0
    log("STATE COMMIT: history %d entry, %d bytes after trimming"
        % (len(trimmed), os.path.getsize(path)))
    return len(trimmed)


def _git(args, base, check=False):
    """ينفّذ أمر git ويرجع (نجح، الخرج). مابيرميش."""
    try:
        r = subprocess.run(["git"] + args, cwd=base, capture_output=True,
                           text=True, timeout=120)
    except Exception as e:
        return False, repr(e)[:200]
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    if r.returncode != 0 and check:
        return False, out[:300]
    return r.returncode == 0, out[:300]


def run_label(st):
    """معرّف التشغيل الحالي.

    GITHUB_RUN_ID الأول: الحالة المستعادة من الريبو فيها رقم تشغيل قديم،
    والرسالة كانت بتقول «run 51316191580» على تشغيل تاني خالص.
    """
    current = str(os.environ.get("GITHUB_RUN_ID") or "").strip()
    if current:
        return current
    run = (st or {}).get("run") or {}
    if isinstance(run, dict) and run.get("id"):
        return str(run["id"])
    return "local"


def published_ids(st):
    """معرّفات اللي اتنشر في التشغيل ده (لو فيه)."""
    job = (st or {}).get("job") or {}
    out = []
    for key, name in (("video_id", "yt"), ("fb_video_id", "fb"),
                      ("ig_media_id", "ig")):
        v = job.get(key)
        if v:
            out.append("%s=%s" % (name, v))
    if job.get("tiktok_done"):
        out.append("tt=%s" % (job.get("tiktok_id") or "done"))
    return out


def message(st):
    """رسالة الـcommit: التشغيل والمعرّفات اللي اتنشرت."""
    ids = published_ids(st)
    return "state: run %s%s" % (run_label(st), (" (" + ", ".join(ids) + ")") if ids else "")


def _read_state(base):
    import json
    path = os.path.join(base, "state.json")
    try:
        with open(path, encoding="utf-8") as f:
            st = json.load(f)
        return st if isinstance(st, dict) else {}
    except Exception:
        return {}


def _read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except Exception:
        return None


def _push_after_fetch(base, present, ident, msg, branch, log=print):
    """fetch + reset على الريموت + إعادة ملفات الحالة + commit + push.

    بيرجع True لو اترفع. مابيرميش.
    """
    saved = {f: _read_bytes(os.path.join(base, f)) for f in present}
    ok, out = _git(["fetch", "origin", branch], base)
    if not ok:
        log("STATE COMMIT: git fetch فشل: %s" % out)
        return False
    ok, out = _git(["reset", "--hard", "origin/%s" % branch], base)
    if not ok:
        log("STATE COMMIT: git reset فشل: %s" % out)
        return False
    for name, data in saved.items():
        if data is None:
            continue
        try:
            with open(os.path.join(base, name), "wb") as f:
                f.write(data)
        except Exception as e:
            log("STATE COMMIT: مش قدرت أرجع %s بعد الـreset (%r)" % (name, e))
            return False
    ok, out = _git(["add", "-f"] + present, base)
    if not ok:
        log("STATE COMMIT: git add بعد الـreset فشل: %s" % out)
        return False
    ok, out = _git(["diff", "--cached", "--quiet"], base)
    if ok:
        # مفيش فرق: الريموت عنده نفس الحالة، والمحاولة اللي فشلت كانت تكرار
        return True
    ok, out = _git(ident + ["commit", "-m", msg], base)
    if not ok:
        log("STATE COMMIT: git commit بعد الـreset فشل: %s" % out)
        return False
    ok, out = _git(["push", "origin", "HEAD:%s" % branch], base)
    if not ok:
        log("STATE COMMIT: push بعد الـreset فشل: %s" % out)
        return False
    return True


# نتيجة الكاروسيل: خطوة Carousel بتطبع السطر وتكتبه في /tmp وبس، فبيتشال مع
# الرنر ومحدش يقدر يثبت بعدها إن البوست اتنشر. هنا بناخد الملف المؤقت ونحفظه
# في الريبو كسجل دائم: السطر، ومعرّف البوست، ومعرّف ميديا إنستجرام.
RESULT_DIR = "carousel"

# سطر النتيجة بيكتب معرّف ميديا إنستجرام جوه النص ("IG ok=True id=…")، والملف
# المؤقت مش فيه حقل منفصل ليه، فبنقراه من السطر.
_IG_LINE_RX = re.compile(r"IG ok=(?:True|true) id=([^\s]+)")


def _cairo_stamp(dt=None):
    """طابع القاهرة YYYY-MM-DD-HHMM (زي باقي طوابع الريبو: UTC+2)."""
    import datetime
    d = (dt or datetime.datetime.utcnow()) + datetime.timedelta(hours=2)
    return "%04d-%02d-%02d-%02d%02d" % (d.year, d.month, d.day, d.hour, d.minute)


# الـworkflow الوحيد اللي بينشر كاروسيل وبيحفظ حالة. الملف المؤقت بيتبعت من
# خطوة Carousel جوه نفس الـjob، فلو الحفظ اشتغل في workflow تاني (أو في
# الاختبارات) الملف اللي في /tmp ممكن يكون بقايا تشغيل قديم - وده بيزوّد سطر
# كاروسيل على commit مالوش علاقة بيه. عشان كده بنقبل الملف في الـworkflow ده بس،
# أو لما حد يحدد CAROUSEL_RESULT_FILE بنفسه.
CAROUSEL_WORKFLOWS = ("pipelines",)


def dispatch_inputs():
    """مدخلات الـworkflow_dispatch من ملف الحدث اللي جيت هب بيحطه لكل تشغيل."""
    path = str(os.environ.get("GITHUB_EVENT_PATH") or "").strip()
    if not path:
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    inputs = data.get("inputs") if isinstance(data, dict) else None
    return inputs if isinstance(inputs, dict) else {}


def carousel_slot():
    """ساعة السلوت اللي الـWorker بعتها في الـdispatch، أو None لو مش موجودة.

    النوع كان بيتحدد من ساعة **بدء التشغيل**، وده اللي ضيّع سلوت 05:30 لما
    اتأخر في الطابور. عشان كده السجل بيسجّل ساعة السلوت زي ما وصلت، ولو مش
    موجودة بيكتب null - التخمين من وقت التشغيل هو نفس الباگ.
    """
    raw = dispatch_inputs().get("slot_hour")
    if raw is None:
        raw = os.environ.get("SLOT_HOUR")
    if raw is None:
        return None
    return str(raw).strip() or None


def carousel_result_source():
    """الملف المؤقت اللي الخطوة بتسيب فيه النتيجة، أو None لو إحنا مش في مكانه."""
    explicit = os.environ.get("CAROUSEL_RESULT_FILE")
    if explicit:
        return explicit
    workflow = str(os.environ.get("GITHUB_WORKFLOW") or "").strip()
    if workflow not in CAROUSEL_WORKFLOWS:
        return None
    import tempfile
    return os.path.join(tempfile.gettempdir(), "carousel_result.json")


def result_files(base):
    """سجلات الكاروسيل الموجودة في الريبو، نسبية للـbase."""
    return sorted(os.path.relpath(p, base)
                  for p in glob.glob(os.path.join(base, RESULT_DIR, "*.json")))


def save_carousel_result(base=None, log=print):
    """يحفظ نتيجة الكاروسيل من الملف المؤقت كسجل دائم في الريبو.

    بيرجع المسار النسبي للملف اللي اتكتب، أو None لو مفيش نتيجة.
    """
    base = base or config.BASE
    src = carousel_result_source()
    if not src or not os.path.exists(src):
        return None
    try:
        with open(src, encoding="utf-8") as f:
            data = json.load(f)
    except Exception as e:
        log("STATE COMMIT: نتيجة الكاروسيل مقروشة (%r)" % (e,))
        return None
    if not isinstance(data, dict):
        return None
    rep = data.get("publish") if isinstance(data.get("publish"), dict) else {}
    already = (data.get("already_published")
               if isinstance(data.get("already_published"), dict) else {})
    ids = already or rep
    ig = data.get("instagram") or []
    ig_first = ig[0] if ig and isinstance(ig[0], dict) else {}
    line = str(data.get("line") or "")
    media_id = str(ig_first.get("media_id") or "")
    if not media_id:
        m_ig = _IG_LINE_RX.search(line)
        if m_ig and m_ig.group(1) not in ("-", "None"):
            media_id = m_ig.group(1)
    rec = {
        "line": line,
        "slot": carousel_slot(),
        "post_id": str(ids.get("post_id") or ids.get("id") or ""),
        "permalink": str(ids.get("permalink") or ids.get("permalink_url") or ""),
        "media_id": media_id,
        "already_published": bool(already),
        "slides": len(data.get("slides") or []),
        "written_at": _cairo_stamp(),
    }
    stamp = _cairo_stamp()
    rel = os.path.join(RESULT_DIR, "%s.json" % stamp)
    n = 1
    while os.path.exists(os.path.join(base, rel)):
        n += 1
        rel = os.path.join(RESULT_DIR, "%s-%d.json" % (stamp, n))
    try:
        os.makedirs(os.path.join(base, RESULT_DIR), exist_ok=True)
        with open(os.path.join(base, rel), "w", encoding="utf-8") as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
    except Exception as e:
        log("STATE COMMIT: مش قدرت أكتب سجل الكاروسيل (%r)" % (e,))
        return None
    log("STATE COMMIT: سجل الكاروسيل %s (post %s)"
        % (rel, rec["post_id"] or "-"))
    return rel


def commit(base=None, log=print, push=True, trim=True, branch="main"):
    """يحفظ الحالة في commit ويحاول يرفعها. بيرجع الحالة كنص.

    الحالات: no-files، no-change، add-failed، commit-failed، committed،
    push-failed. مابيرميش في أي حالة - القرار في main.
    """
    base = base or config.BASE
    st = _read_state(base)
    result = save_carousel_result(base, log=log)
    present = [f for f in FILES if os.path.exists(os.path.join(base, f))]
    for rel in result_files(base):
        if rel not in present:
            present.append(rel)
    if not present:
        log("STATE COMMIT: مفيش ملفات حالة تحفظها (%s)" % ", ".join(FILES))
        return "no-files"
    if trim:
        trim_history_file(base, log=log)
    ok, out = _git(["add", "-f"] + present, base)
    if not ok:
        log("STATE COMMIT: git add فشل: %s" % out)
        return "add-failed"
    # أي ملف اتظبط في الفهرس قبل كده في نفس الـjob لازم يتحفظ مع الحالة. سجل
    # التجهيز (prep/<date>-<slot>.json) بيعمله `prep record` بـgit add، وكان
    # بيضيع في مسار إعادة المحاولة: reset --hard بيمسح الفهرس، وبعدين بنرجع
    # ملفات FILES بس، فيفضل سجل قديم (failed) في الريبو والبوابة ترفض النشر.
    ok, out = _git(["diff", "--cached", "--name-only"], base)
    staged = [p for p in (out or "").splitlines() if p.strip()]
    present = list(dict.fromkeys(present + staged))
    ok, out = _git(["diff", "--cached", "--quiet"], base)
    if ok:
        log("STATE COMMIT: مفيش تغيير في الحالة، مش هعمل commit")
        return "no-change"
    ident = ["-c", "user.name=autovideo-bot", "-c", "user.email=autovideo@users.noreply.github.com"]
    msg = message(st)
    if result:
        msg = "%s + %s" % (msg, result)
    ok, out = _git(ident + ["commit", "-m", msg], base)
    if not ok:
        log("STATE COMMIT: git commit فشل: %s" % out)
        return "commit-failed"
    log("STATE COMMIT: %s" % msg)
    if not push:
        return "committed"
    ok, out = _git(["push", "origin", "HEAD:%s" % branch], base)
    if ok:
        log("STATE COMMIT: اترفع")
        return "committed"
    # race: حد تاني رفع في نفس الوقت. بنجيب الريموت، بنرجع عليه، بنعيد ملفات
    # الحالة (اللي كانت هتتمسح مع reset) وبنعمل commit ونبعت تاني.
    log("STATE COMMIT: push فشل (%s) - بحاول تاني بعد ما آخد الريموت" % out)
    if _push_after_fetch(base, present, ident, msg, branch, log):
        log("STATE COMMIT: اترفع من المحاولة التانية")
        return "committed"
    log("STATE COMMIT: push فشل تاني - الحالة اتحفظت محليًا ومش مرفوعة")
    return "push-failed"


FAILED_STATES = ("add-failed", "commit-failed", "push-failed")


def main(argv=None):
    """يرجع 0 لو الحالة اتحفظت وارتفعت، و1 لو ضاعت.

    الحالة الضايعة معناها التشغيل اللي بعده ممكن يعيد نشر فيديو اتنشر خلاص،
    فمش مسموح إن التشغيل يبان ناجح.
    """
    status = commit()
    if status in FAILED_STATES:
        print("::error::STATE COMMIT FAILED (%s) - الحالة مش محفوظة في الريبو، "
              "والتشغيل اللي بعده ممكن يكرر النشر" % status, flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
