#!/usr/bin/env python3
"""doctor.py — فحص وإصلاح آمن لمشروع autovideo.

الفحص (قراءة فقط):
    python doctor.py              فحص سريع
    python doctor.py --deep       + فحص التوكنات من الإنترنت (قراءة فقط)
    python doctor.py --tests      + تشغيل الاختبارات
    python doctor.py --json       الناتج JSON (للوحة)

الإصلاح (إصلاحات معروفة وآمنة فقط، مفيش تعديل على كود المشروع):
    python doctor.py --fix        ينفّذ الإصلاحات المتاحة بعد الفحص

الإصلاحات المتاحة:
    chmod_scripts      chmod +x للسكربتات اللي الكرون بينادي عليها
    start_crond        تشغيل crond لو واقف
    cron_names         تصحيح اسم ملف غلط في الكرون (لو فيه اسم شبهه جدًا)
    restore_truncated  استرجاع نسخة سليمة من git لملف اتفضّى، في ملف
                       جنبه باسم *.restored.py (مش بيكتب فوق الأصل)
"""
import os
import re
import sys
import json
import time
import shutil
import difflib
import argparse
import subprocess

BASE = os.path.dirname(os.path.abspath(__file__))
SKIP_DIRS = {"archive", "work", ".git", "__pycache__", "node_modules"}
BACKUP_DIR = os.path.expanduser("~/.doctor_backups")
LOG_ERR = re.compile(r"❌|FAILED|Traceback|UPLOAD FAILED|فشل|Error", re.I)
SECRET_RE = re.compile(
    r"(secret|token|key|password)[A-Za-z_]*\s*=\s*['\"][A-Za-z0-9_./+=-]{20,}['\"]"
    r"|AIza[0-9A-Za-z_-]{30,}|EAA[0-9A-Za-z]{40,}|GOCSPX-[0-9A-Za-z_-]{10,}", re.I)
REQUIRED_KEYS = ("yt_client_id", "yt_client_secret", "yt_refresh_token",
                 "page_token", "ig_user_id")
# بعض المفاتيح ليها اسمين في المشروع (setup_fb.py بيكتب fb_page_token،
# وبعض الملفات القديمة بتقرأ page_token). بنقبل أي اسم منهم.
KEY_ALIASES = {"page_token": ("fb_page_token", "page_token")}


def _cfg_get(cfg, name):
    """قيمة المفتاح بأي اسم من أسمائه."""
    for n in KEY_ALIASES.get(name, (name,)):
        if cfg.get(n):
            return cfg[n]
    return None


# ───────────────────────── أدوات مساعدة ─────────────────────────
def sh(cmd, timeout=30, env=None, inp=None):
    try:
        r = subprocess.run(cmd, shell=isinstance(cmd, str), cwd=BASE,
                           capture_output=True, text=True, timeout=timeout,
                           env=env, input=inp)
        return r.returncode, (r.stdout or "") + (r.stderr or "")
    except subprocess.TimeoutExpired:
        return 124, "timeout"
    except Exception as e:  # noqa
        return 1, repr(e)


def mask(s):
    """يخفي أي نص طويل شبه المفتاح قبل ما يتعرض."""
    return re.sub(r"[A-Za-z0-9_\-./+=]{28,}", "…", str(s))


def R(name, status, detail="", fix=None):
    return {"name": name, "status": status, "detail": detail, "fix": fix}


def walk_files(exts):
    out = []
    for root, dirs, files in os.walk(BASE):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for f in files:
            if f.endswith(exts):
                out.append(os.path.join(root, f))
    return sorted(out)


def rel(p):
    return os.path.relpath(p, BASE)


def load_cfg():
    try:
        with open(os.path.join(BASE, "config.json"), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def in_git():
    return sh("git rev-parse --is-inside-work-tree")[0] == 0


# ───────────────────────── الفحوصات ─────────────────────────
def check_syntax():
    bad = []
    for p in walk_files((".py",)):
        try:
            with open(p, encoding="utf-8") as f:
                compile(f.read(), p, "exec")
        except SyntaxError as e:
            bad.append("%s:%s" % (rel(p), e.lineno))
        except Exception as e:  # noqa
            bad.append("%s:%s" % (rel(p), type(e).__name__))
    if bad:
        return R("صياغة الكود", "fail", "أخطاء في: " + "، ".join(bad[:6]))
    return R("صياغة الكود", "ok", "كل ملفات بايثون سليمة")


def good_version(name):
    """يرجّع (commit, محتوى) لأحدث نسخة سليمة (أكبر من 200 حرف) في git."""
    if not in_git():
        return None
    rc, out = sh(["git", "log", "--format=%h", "--", name])
    for h in out.split():
        rc2, content = sh(["git", "show", "%s:%s" % (h, name)])
        if rc2 == 0 and len(content) > 200:
            return h, content
    return None


def tiny_root_files():
    """ملفات بايثون في الجذر شبه فاضية. في git: بس اللي ليها نسخة سليمة قبل كده."""
    out = []
    for f in sorted(os.listdir(BASE)):
        p = os.path.join(BASE, f)
        if (f.endswith(".py") and not f.startswith("__") and os.path.isfile(p)
                and os.path.getsize(p) < 40):
            if in_git() and not good_version(f):
                continue
            out.append(p)
    return out


def check_truncated():
    tiny = tiny_root_files()
    if not tiny:
        return R("ملفات فاضية", "ok", "مفيش ملف اتفضّى")
    names = "، ".join(os.path.basename(p) for p in tiny)
    return R("ملفات فاضية", "fail", "ملفات شبه فاضية: " + names,
             fix="restore_truncated")


def parse_cron(text):
    """يطلّع مسارات السكربتات (.sh / .py) بس من سطور الكرون.
    بيتجاهل cd وملفات اللوج والمجلدات، وبيفك $HOME و~."""
    paths = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" in line.split()[0]:
            continue
        parts = line.split(None, 5)
        if len(parts) < 6:
            continue
        for tok in parts[5].replace("&&", " ").replace(";", " ").split():
            tok = tok.strip("\"'")
            if not tok.endswith((".sh", ".py")):
                continue
            tok = os.path.expandvars(os.path.expanduser(tok))
            if "/" in tok:
                paths.append(tok)
    return sorted(set(paths))


def cron_entries():
    rc, out = sh("crontab -l")
    if rc != 0:
        return None
    return parse_cron(out)


def cron_problems():
    paths = cron_entries()
    if paths is None:
        return None, [], []
    missing, noexec = [], []
    for p in paths:
        if not os.path.exists(p):
            missing.append(p)
        elif p.endswith(".sh") and not os.access(p, os.X_OK):
            noexec.append(p)
    return paths, missing, noexec


def closest(p):
    d, b = os.path.split(p)
    try:
        c = difflib.get_close_matches(b, os.listdir(d), n=1, cutoff=0.85)
    except Exception:
        c = []
    return os.path.join(d, c[0]) if c else None


def check_cron():
    paths, missing, noexec = cron_problems()
    if paths is None:
        return R("الكرون", "warn", "مفيش crontab متسجّل")
    if not paths:
        return R("الكرون", "ok", "مفيش مهام بملفات")
    if missing:
        names = "، ".join(os.path.basename(p) for p in missing[:4])
        fixable = all(closest(p) for p in missing)
        return R("الكرون", "fail", "بينادي على ملف مش موجود: " + names,
                 fix="cron_names" if fixable else None)
    if noexec:
        names = "، ".join(os.path.basename(p) for p in noexec[:4])
        return R("الكرون", "warn", "ملفات مش قابلة للتشغيل: " + names,
                 fix="chmod_scripts")
    return R("الكرون", "ok", "%d مهمة، كل ملفاتها موجودة وقابلة للتشغيل" % len(paths))


def check_crond():
    rc, _ = sh("pgrep -x crond")
    if rc == 127:
        return R("خدمة الكرون", "warn", "pgrep مش موجود")
    if rc == 0:
        return R("خدمة الكرون", "ok", "crond شغّال")
    return R("خدمة الكرون", "fail", "crond واقف", fix="start_crond")


def check_config():
    cfg = load_cfg()
    if cfg is None:
        return R("config.json", "warn", "مش موجود أو مش JSON سليم")
    miss = [k for k in REQUIRED_KEYS if not _cfg_get(cfg, k)]
    if in_git() and sh("git ls-files --error-unmatch config.json")[0] == 0:
        return R("config.json", "fail", "متسجّل في git! فيه أسرار")
    if miss:
        return R("config.json", "warn", "مفاتيح ناقصة: " + "، ".join(miss))
    return R("config.json", "ok", "كل المفاتيح موجودة وخارج git")


def check_secrets():
    hits = []
    me = os.path.abspath(__file__)
    for p in walk_files((".py", ".sh")):
        if os.path.abspath(p) == me:
            continue
        try:
            with open(p, encoding="utf-8", errors="replace") as f:
                for i, line in enumerate(f, 1):
                    if SECRET_RE.search(line):
                        hits.append("%s:%d" % (rel(p), i))
        except Exception:
            pass
    if hits:
        return R("أسرار في الكود", "fail",
                 "قيم مكتوبة في: " + "، ".join(hits[:5]))
    return R("أسرار في الكود", "ok", "مفيش أسرار مكتوبة")


def tail_lines(path, n=150):
    try:
        with open(path, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 65536))
            data = f.read().decode("utf-8", errors="replace")
        return data.splitlines()[-n:]
    except Exception:
        return []


def check_logs():
    now = time.time()
    found = []
    for name in sorted(os.listdir(BASE)):
        if not name.endswith(".log"):
            continue
        p = os.path.join(BASE, name)
        if now - os.path.getmtime(p) > 48 * 3600:
            continue
        bad = [l for l in tail_lines(p) if LOG_ERR.search(l)]
        if bad:
            found.append((name, len(bad), mask(bad[-1].strip())[:110]))
    if not found:
        return R("السجلات", "ok", "مفيش أخطاء في سجلات آخر يومين")
    det = " | ".join("%s (%d): %s" % f for f in found[:3])
    return R("السجلات", "warn", det)


def check_import():
    rc, out = sh([sys.executable, "-c", "import auto_video_candidate"], timeout=90)
    if rc == 0:
        return R("تحميل الكود الأساسي", "ok", "auto_video_candidate بيتحمّل")
    last = (out.strip().splitlines() or ["?"])[-1]
    return R("تحميل الكود الأساسي", "fail", mask(last)[:140])


def check_disk():
    free = shutil.disk_usage(BASE).free / 1e9
    if free < 0.5:
        return R("المساحة", "fail", "%.1f GB فاضية بس" % free)
    if free < 2:
        return R("المساحة", "warn", "%.1f GB فاضية" % free)
    return R("المساحة", "ok", "%.1f GB فاضية" % free)


def check_git():
    if not in_git():
        return R("git", "info", "المشروع مش git")
    rc, out = sh("git status --short")
    n = len([l for l in out.splitlines() if l.strip()])
    if n:
        return R("git", "info", "%d ملف معدّل أو غير متسجّل" % n)
    return R("git", "ok", "كل حاجة متسجّلة")


def check_tokens():
    import requests
    cfg = load_cfg() or {}
    page_token = _cfg_get(cfg, "page_token")
    res = []
    if cfg.get("yt_refresh_token"):
        try:
            r = requests.post("https://oauth2.googleapis.com/token", timeout=20, data={
                "client_id": cfg.get("yt_client_id"),
                "client_secret": cfg.get("yt_client_secret"),
                "refresh_token": cfg.get("yt_refresh_token"),
                "grant_type": "refresh_token"})
            if r.status_code == 200:
                res.append(R("توكن يوتيوب", "ok", "شغّال"))
            else:
                err = r.json().get("error", r.status_code)
                res.append(R("توكن يوتيوب", "fail", "مرفوض: %s" % err))
        except Exception as e:  # noqa
            res.append(R("توكن يوتيوب", "warn", "تعذّر الفحص: " + mask(repr(e))[:80]))
    for label, url, extra in (
            ("توكن فيسبوك", "https://graph.facebook.com/v19.0/me", {}),
            ("حساب إنستجرام", "https://graph.facebook.com/v19.0/%s" % cfg.get("ig_user_id"),
             {"fields": "username"})):
        if not page_token or (label == "حساب إنستجرام" and not cfg.get("ig_user_id")):
            continue
        try:
            r = requests.get(url, params=dict(extra, access_token=page_token), timeout=20)
            if r.status_code == 200:
                res.append(R(label, "ok", "شغّال"))
            else:
                e = r.json().get("error", {})
                res.append(R(label, "fail", "مرفوض: %s (code %s)" % (
                    mask(e.get("message", r.status_code))[:70], e.get("code"))))
        except Exception as e:  # noqa
            res.append(R(label, "warn", "تعذّر الفحص: " + mask(repr(e))[:80]))
    return res


def check_tests():
    env = dict(os.environ, PYTHONPATH=BASE)
    res = []
    tdir = os.path.join(BASE, "tests")
    if not os.path.isdir(tdir):
        return [R("الاختبارات", "info", "مفيش مجلد tests")]
    for f in sorted(os.listdir(tdir)):
        if not (f.startswith("test_") and f.endswith(".py")):
            continue
        p = os.path.join(tdir, f)
        try:
            src = open(p, encoding="utf-8").read()
        except Exception:
            continue
        pytest_style = bool(re.search(r"^\s*def test_|unittest\.TestCase", src, re.M))
        cmd = [sys.executable, "-m", "pytest", p, "-q"] if pytest_style else [sys.executable, p]
        rc, out = sh(cmd, timeout=120, env=env)
        last = (out.strip().splitlines() or [""])[-1]
        res.append(R("اختبار " + f, "ok" if rc == 0 else "fail",
                     "نجح" if rc == 0 else mask(last)[:110]))
    return res or [R("الاختبارات", "info", "مفيش اختبارات")]


def run_checks(deep=False, tests=False):
    results = [check_syntax(), check_truncated(), check_import(), check_cron(),
               check_crond(), check_config(), check_secrets(), check_logs(),
               check_disk(), check_git()]
    if deep:
        results += check_tokens()
    if tests:
        results += check_tests()
    return results


# ───────────────────────── الإصلاحات ─────────────────────────
def backup_crontab():
    os.makedirs(BACKUP_DIR, exist_ok=True)
    rc, out = sh("crontab -l")
    path = os.path.join(BACKUP_DIR, "crontab_%s.txt" % time.strftime("%Y%m%d_%H%M%S"))
    with open(path, "w", encoding="utf-8") as f:
        f.write(out if rc == 0 else "")
    return path


def fix_chmod_scripts():
    _, _, noexec = cron_problems()
    done = []
    for p in noexec or []:
        os.chmod(p, os.stat(p).st_mode | 0o111)
        done.append(os.path.basename(p))
    return "chmod +x: " + ("، ".join(done) if done else "مفيش حاجة")


def fix_start_crond():
    try:
        subprocess.Popen(["crond"], cwd=BASE, start_new_session=True,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as e:  # noqa
        return "فشل تشغيل crond: " + repr(e)
    time.sleep(1.5)
    return "crond اشتغل" if sh("pgrep -x crond")[0] == 0 else "حاولت أشغّله ومشتغلش، شغّله بإيدك"


def fix_cron_names():
    _, missing, _ = cron_problems()
    if not missing:
        return "مفيش أسماء غلط"
    rc, text = sh("crontab -l")
    if rc != 0:
        return "تعذّرت قراءة crontab"
    changes = []
    for bad in missing:
        good = closest(bad)
        if not good:
            continue
        new = text.replace(bad, good)
        if new == text:
            new = text.replace(os.path.basename(bad), os.path.basename(good))
        text = new
        changes.append("%s → %s" % (os.path.basename(bad), os.path.basename(good)))
    if not changes:
        return "مالقيتش اسم شبهه، صلّحه بإيدك"
    bk = backup_crontab()
    rc, out = sh("crontab -", inp=text)
    if rc != 0:
        return "فشل حفظ crontab: " + mask(out)[:80]
    return "اتصلّح: %s (نسخة احتياطية: %s)" % ("، ".join(changes), bk)


def fix_restore_truncated():
    if not in_git():
        return "فشل: مفيش git، مش هقدر أسترجع"
    msgs = []
    for p in tiny_root_files():
        name = os.path.basename(p)
        gv = good_version(name)
        if not gv:
            msgs.append("%s: مالقيتش نسخة سليمة في التاريخ" % name)
            continue
        h, content = gv
        dest = os.path.join(BASE, name[:-3] + ".restored.py")
        with open(dest, "w", encoding="utf-8") as f:
            f.write(content)
        msgs.append("%s: نسخة من commit %s في %s (راجعها وانسخها بإيدك)" % (
            name, h, os.path.basename(dest)))
    return " | ".join(msgs) or "مفيش ملفات فاضية"


FIXES = {
    "chmod_scripts": fix_chmod_scripts,
    "start_crond": fix_start_crond,
    "cron_names": fix_cron_names,
    "restore_truncated": fix_restore_truncated,
}


def apply_fixes(ids):
    out = []
    for i in ids:
        fn = FIXES.get(i)
        if not fn:
            out.append({"fix": i, "ok": False, "msg": "إصلاح غير معروف"})
            continue
        try:
            msg = fn()
            ok = not msg.startswith(("فشل", "تعذّر", "حاولت", "مالقيتش"))
            out.append({"fix": i, "ok": ok, "msg": msg})
        except Exception as e:  # noqa
            out.append({"fix": i, "ok": False, "msg": mask(repr(e))[:120]})
    return out


# ───────────────────────── سطر الأوامر ─────────────────────────
ICON = {"ok": "✅", "warn": "⚠️", "fail": "❌", "info": "ℹ️"}


def main():
    ap = argparse.ArgumentParser(description="فحص وإصلاح مشروع autovideo")
    ap.add_argument("--deep", action="store_true", help="فحص التوكنات من الإنترنت")
    ap.add_argument("--tests", action="store_true", help="تشغيل الاختبارات")
    ap.add_argument("--fix", action="store_true", help="تنفيذ الإصلاحات المتاحة")
    ap.add_argument("--only", default="", help="إصلاحات محددة فقط (مفصولة بفاصلة)")
    ap.add_argument("--json", action="store_true", help="ناتج JSON")
    a = ap.parse_args()

    results = run_checks(deep=a.deep, tests=a.tests)
    fixes_done = []
    if a.fix:
        ids = sorted({r["fix"] for r in results if r["fix"]})
        if a.only:
            want = {x.strip() for x in a.only.split(",") if x.strip()}
            ids = [i for i in ids if i in want]
        fixes_done = apply_fixes(ids)
        results = run_checks(deep=a.deep, tests=a.tests)

    if a.json:
        print(json.dumps({"results": results, "fixes": fixes_done,
                          "fixable": sorted({r["fix"] for r in results if r["fix"]})},
                         ensure_ascii=False))
        return 0

    for r in results:
        line = "%s %s: %s" % (ICON.get(r["status"], "•"), r["name"], r["detail"])
        if r["fix"]:
            line += "   [إصلاح: %s]" % r["fix"]
        print(line)
    if fixes_done:
        print("\nالإصلاحات:")
        for f in fixes_done:
            print(" %s %s: %s" % ("✅" if f["ok"] else "❌", f["fix"], f["msg"]))
    fixable = sorted({r["fix"] for r in results if r["fix"]})
    if fixable and not a.fix:
        print("\nلتنفيذ الإصلاحات المتاحة (%s): python doctor.py --fix" % "، ".join(fixable))
    return 1 if any(r["status"] == "fail" for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
