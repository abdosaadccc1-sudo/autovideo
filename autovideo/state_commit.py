"""حفظ state.json و history.json جوه الريبو بعد كل تشغيل على GitHub Actions.

كل تشغيل بيبدأ من نسخة نضيفة، فبدون الحفظ ده كل تشغيل بينسى المواضيع اللي
نشرها والمهمة اللي كانت شغالة، وده معناه نشر مكرر. الفشل هنا (race على الـpush،
شبكة، صلاحيات) بيتكتب في اللوج ومابيوقفش التشغيل: الفيديو اتنشر خلاص، وضياع
الحفظ مش سبب كافٍ لاعتبار التشغيل فاشل.

الملفات دي في .gitignore، فبنستخدم git add -f.
"""
import json
import os
import re
import shutil
import subprocess
import sys

from autovideo import config

FILES = ("state.json", "history.json", "pace_history.json",
         "upload_errors.jsonl")

# history.json الكامل بيقعد على الجهاز (وبيبقى في history_full.json بعد الحفظ)،
# واللي بيتدفع للريبو نسخة مقلّمة: اللي منع التكرار والاستكمال محتاجه بس.
# الجسم الكامل للمهمة (نص كل مشهد، أوصاف، وسوم، كابشنات) وعشرات المسارات
# المحلية مش لازمة في الريبو، وبتخلي الملف نص ميجا.
HISTORY_KEEP = ("id", "date", "topic", "title", "type", "want",
                "yt", "fb", "tt", "ig", "ig_media_id",
                "video_id", "fb_video_id", "tiktok_id", "tiktok_draft_id", "tt_status", "tt_draft_id", "tt_public_id")

_PATH_RX = re.compile(r"^(?:/|[A-Za-z]:[\\/]|~/)")

# سطر سجله اختبار مش نشر: عنوانه بينتهي بـ" - None" ومفيش عليه أي معرّف منصة.
# دي مخلفات اختبارات الأذكار القديمة، اللي كانت بتكتب في history.json الحقيقي
# (اتصلحت في e1b316a). السطور دي مش نشر حقيقي، وبتتشال من النسخة المدفوعة.
_NONE_TAIL_RX = re.compile(r"\s+-\s+None\s*$")
_PLATFORM_KEYS = ("yt", "fb", "ig", "video_id", "fb_video_id", "ig_media_id",
                  "tiktok_id", "tiktok_draft_id")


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
    if job.get("tiktok_id"):
        out.append("tt=%s" % job["tiktok_id"])
    elif job.get("tiktok_draft_id"):
        out.append("tt_draft=%s" % job["tiktok_draft_id"])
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


def commit(base=None, log=print, push=True, trim=True, branch="main"):
    """يحفظ الحالة في commit ويحاول يرفعها. بيرجع الحالة كنص.

    الحالات: no-files، no-change، add-failed، commit-failed، committed،
    push-failed. مابيرميش في أي حالة - القرار في main.
    """
    base = base or config.BASE
    st = _read_state(base)
    present = [f for f in FILES if os.path.exists(os.path.join(base, f))]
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
