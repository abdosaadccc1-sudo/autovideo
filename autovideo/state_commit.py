"""حفظ state.json و history.json جوه الريبو بعد كل تشغيل على GitHub Actions.

كل تشغيل بيبدأ من نسخة نضيفة، فبدون الحفظ ده كل تشغيل بينسى المواضيع اللي
نشرها والمهمة اللي كانت شغالة، وده معناه نشر مكرر. الفشل هنا (race على الـpush،
شبكة، صلاحيات) بيتكتب في اللوج ومابيوقفش التشغيل: الفيديو اتنشر خلاص، وضياع
الحفظ مش سبب كافٍ لاعتبار التشغيل فاشل.

الملفات دي في .gitignore، فبنستخدم git add -f.
"""
import os
import subprocess
import sys

from autovideo import config

FILES = ("state.json", "history.json", "pace_history.json")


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
    """معرّف التشغيل من الحالة أو من بيئة Actions."""
    run = (st or {}).get("run") or {}
    if isinstance(run, dict) and run.get("id"):
        return str(run["id"])
    return os.environ.get("GITHUB_RUN_ID") or "local"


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


def commit(base=None, log=print, push=True):
    """يحفظ الملفين في commit ويحاول يرفعه. بيرجع True لو حصل commit.

    مابيرميش في أي حالة: الفشل بيتطبع وبيترجع False.
    """
    base = base or config.BASE
    st = _read_state(base)
    present = [f for f in FILES if os.path.exists(os.path.join(base, f))]
    if not present:
        log("STATE COMMIT: مفيش ملفات حالة تحفظها (%s)" % ", ".join(FILES))
        return False
    ok, out = _git(["add", "-f"] + present, base)
    if not ok:
        log("STATE COMMIT: git add فشل: %s" % out)
        return False
    ok, out = _git(["diff", "--cached", "--quiet"], base)
    if ok:
        log("STATE COMMIT: مفيش تغيير في الحالة، مش هعمل commit")
        return False
    ident = ["-c", "user.name=autovideo-bot", "-c", "user.email=autovideo@users.noreply.github.com"]
    msg = message(st)
    ok, out = _git(ident + ["commit", "-m", msg], base)
    if not ok:
        log("STATE COMMIT: git commit فشل: %s" % out)
        return False
    log("STATE COMMIT: %s" % msg)
    if not push:
        return True
    ok, out = _git(["push"], base)
    if ok:
        log("STATE COMMIT: اترفع")
        return True
    # race: حد تاني رفع في نفس الوقت، أو الشبكة قطعت. بنحاول مرة واحدة بعد rebase
    log("STATE COMMIT: push فشل (%s) - بحاول تاني بعد rebase" % out)
    _git(["pull", "--rebase", "--autostash"], base)
    ok, out = _git(["push"], base)
    if ok:
        log("STATE COMMIT: اترفع من المحاولة التانية")
    else:
        log("STATE COMMIT: push فشل تاني (%s) - الحالة مش محفوظة، والتشغيل بيكمل" % out)
    return True


def main(argv=None):
    commit()
    return 0


if __name__ == "__main__":
    sys.exit(main())
