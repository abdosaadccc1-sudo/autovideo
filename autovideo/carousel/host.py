"""رفع شرائح الكاروسيل على branch منفصل وإرجاع روابط raw.

إنستجرام بيسحب الصور من روابط عامة مش من ملفات. الريبو عام، فـ
raw.githubusercontent.com بيكفي ومابيحتاجش استضافة خارجية.

الـbranch: `carousel-assets` (orphan، بيتصفّر كل تشغيل بـforce push).
السبب: لو رفعنا على main، ١٠ صور × ٣ تشغيلات يوميًا = ~١٠ ميجا في اليوم
والريبو بيتضخم. إنستجرام بيسحب الصورة مرة واحدة وقت النشر، فمش محتاجها
تفضل موجودة.

التوكن: مفيش توكن في الـenv بتاع خطوة الكاروسيل (الـworkflow بيبعت PUBLISH
بس)، بس `actions/checkout` بيحفظ الـcredentials في git، فبنرفع بـgit
plumbing (hash-object → mktree → commit-tree → push) زي ما state_commit
بيعمل. لو فيه GITHUB_TOKEN في الـenv بنستخدم REST كخطة بديلة.
"""
import base64
import datetime
import os
import subprocess

import requests

RAW = "https://raw.githubusercontent.com/%s/%s/%s"
ASSETS_BRANCH = "carousel-assets"
BOT_NAME = "github-actions[bot]"
BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com"


def _env(name, alt=None):
    return (os.environ.get(name) or (os.environ.get(alt) if alt else "") or "").strip()


def _git(args, cwd, data=None):
    """(نجح؟, المخرجات). مابيرميش استثناء: الفشل جزء من التقرير."""
    env = dict(os.environ)
    env.setdefault("GIT_AUTHOR_NAME", BOT_NAME)
    env.setdefault("GIT_AUTHOR_EMAIL", BOT_EMAIL)
    env.setdefault("GIT_COMMITTER_NAME", BOT_NAME)
    env.setdefault("GIT_COMMITTER_EMAIL", BOT_EMAIL)
    try:
        p = subprocess.run(["git"] + args, cwd=cwd, input=data,
                           capture_output=True, text=True, env=env, timeout=180)
    except Exception as e:                          # مفيش git أو timeout
        return False, repr(e)[:300]
    out = ((p.stdout or "") + (p.stderr or "")).strip()
    return p.returncode == 0, out


def repo_root(start=None):
    ok, out = _git(["rev-parse", "--show-toplevel"], start or os.getcwd())
    return out if ok else ""


def _wait_public(urls, wait=90, http=requests, log=print, sleep=None):
    """يستنى لحد ما الروابط تبقى شغالة فعلًا على raw (الـCDN بياخد ثواني)."""
    if sleep is None:
        import time as _time
        sleep = _time.sleep
    if not urls:
        return []
    deadline = int(wait)
    waited = 0
    while True:
        bad = []
        for u in urls:
            try:
                r = http.head(u, timeout=20, allow_redirects=True)
                code = getattr(r, "status_code", 0)
            except Exception:
                code = 0
            if code != 200:
                bad.append((u, code))
        if not bad:
            return []
        if waited >= deadline:
            log("HOST: %d رابط لسه مش شغال بعد %d ثانية" % (len(bad), waited))
            return bad
        sleep(5)
        waited += 5


def _rest_upload(paths, repo, branch, token, folder, http=requests, log=print):
    """خطة بديلة: REST API بتوكن. بترجع (الروابط، التقرير) أو (None, تقرير فشل)."""
    api = "https://api.github.com/repos/%s/contents/" % repo
    headers = {"Authorization": "token " + token,
               "Accept": "application/vnd.github+json"}
    urls = []
    for path in paths:
        name = os.path.basename(path)
        rel = "%s/%s" % (folder, name)
        try:
            with open(path, "rb") as fh:
                body = base64.b64encode(fh.read()).decode("ascii")
            payload = {"message": "carousel: شرائح %s" % folder, "content": body,
                       "branch": branch}
            cur = http.get(api + rel, headers=headers, params={"ref": branch}, timeout=30)
            if getattr(cur, "status_code", 0) == 200:
                payload["sha"] = (cur.json() or {}).get("sha")
            r = http.put(api + rel, headers=headers, json=payload, timeout=60)
            if getattr(r, "status_code", 0) >= 400:
                return None, "رفع %s فشل: HTTP %s %s" % (
                    name, getattr(r, "status_code", "?"), str(r.text)[:200])
        except Exception as e:
            return None, "رفع %s وقع: %r" % (name, e)
        urls.append(RAW % (repo, branch, rel))
    return urls, None


def commit_slides(paths, repo=None, branch=None, token=None, date=None,
                  http=requests, log=print, subdir=None, wait=90, root=None,
                  sleep=None):
    """(الروابط، التقرير). بيرفع كل شريحة على branch الشرائح ويرجّع رابط raw.

    الـbranch بيتبني من الصفر في كل تشغيل (commit من غير parent) وبيتصبّ
    عليه force، فاللي قبله بيتشال ومساحة الريبو مابتكبرش.
    """
    paths = [p for p in (paths or []) if p]
    repo = repo or _env("GITHUB_REPOSITORY")
    branch = branch or ASSETS_BRANCH
    token = token or _env("GITHUB_TOKEN", "GH_TOKEN")
    date = date or datetime.date.today().isoformat()
    folder = "%s" % date
    report = {"ok": False, "urls": [], "error": None, "dir": folder,
              "repo": repo, "branch": branch, "how": None, "commit": None}
    if not paths:
        report["error"] = "مفيش شرائح ترفع"
        return [], report
    if not repo:
        report["error"] = "مفيش GITHUB_REPOSITORY - مفيش رفع للشرائح"
        log("HOST: %s" % report["error"])
        return [], report

    root = root or repo_root(os.path.dirname(paths[0])) or repo_root()
    entries = []
    if root:
        for path in paths:
            ok, sha = _git(["hash-object", "-w", os.path.abspath(path)], root)
            if not ok:
                entries = []
                report["error"] = "hash-object فشل: %s" % (sha[:200],)
                break
            entries.append((os.path.basename(path), sha))
    if entries:
        lines = "".join("100644 blob %s\t%s\n" % (sha, name) for name, sha in entries)
        ok, subtree = _git(["mktree"], root, data=lines)
        if not ok:
            report["error"] = "mktree فشل: %s" % (subtree[:200],)
            entries = []
        else:
            ok, tree = _git(["mktree"], root,
                            data="040000 tree %s\t%s\n" % (subtree.strip(), folder))
            if not ok:
                report["error"] = "mktree (المجلد) فشل: %s" % (tree[:200],)
                entries = []
            else:
                msg = "carousel: شرائح %s" % folder
                ok, commit = _git(["commit-tree", tree.strip(), "-m", msg], root)
                if not ok:
                    report["error"] = "commit-tree فشل: %s" % (commit[:200],)
                    entries = []
                else:
                    commit = commit.strip().splitlines()[0].strip()
                    ok, out = _git(["push", "--force", "origin",
                                    "%s:refs/heads/%s" % (commit, branch)], root)
                    if not ok:
                        report["error"] = "push فشل: %s" % (out[:300],)
                        entries = []
                    else:
                        report["commit"] = commit
                        report["how"] = "git"
                        urls = [RAW % (repo, branch, "%s/%s" % (folder, name))
                                for name, _sha in entries]
                        report["urls"] = urls
                        log("HOST: %d شريحة مرفوعة على %s (%s)" % (len(urls), branch, folder))
                        bad = _wait_public(urls, wait=wait, http=http, log=log, sleep=sleep)
                        if bad:
                            report["error"] = ("الروابط مش شغالة: %s"
                                               % ", ".join("%s=%s" % (u.rsplit("/", 1)[-1], c)
                                                           for u, c in bad[:4]))
                            return [], report
                        report["ok"] = len(urls) == len(paths) and bool(urls)
                        return urls, report

    # git مامعاناش → REST بتوكن لو موجود
    if token:
        urls, err = _rest_upload(paths, repo, branch, token, folder, http=http, log=log)
        if urls:
            report.update({"ok": len(urls) == len(paths), "urls": urls, "how": "rest"})
            log("HOST: %d شريحة مرفوعة على %s (REST)" % (len(urls), branch))
            bad = _wait_public(urls, wait=wait, http=http, log=log, sleep=sleep)
            if bad:
                report["error"] = "الروابط مش شغالة بعد الرفع"
                report["ok"] = False
                return [], report
            return urls, report
        report["error"] = report["error"] or err
    if not report["error"]:
        report["error"] = "مفيش git ولا GITHUB_TOKEN - مفيش رفع للشرائح"
    log("HOST: %s" % report["error"])
    return [], report
