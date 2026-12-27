"""رفع شرائح الكاروسيل على الريبو العام وإرجاع روابط raw.

إنستجرام بيسحب الصور من روابط عامة مش من ملفات. الريبو عام، فـ
raw.githubusercontent.com بيكفي ومابيحتاجش استضافة خارجية.

التوكن: GITHUB_TOKEN (موجود في أي Actions run بصلاحية contents: write).
"""
import base64
import datetime
import os

import requests

RAW = "https://raw.githubusercontent.com/%s/%s/%s"


def _env(name, alt=None):
    return (os.environ.get(name) or (os.environ.get(alt) if alt else "") or "").strip()


def commit_slides(paths, repo=None, branch=None, token=None, date=None,
                  http=requests, log=print, subdir="assets/carousel"):
    """(الروابط، التقرير). بيرفع كل شريحة ويرجّع رابط raw لكل واحدة."""
    repo = repo or _env("GITHUB_REPOSITORY")
    branch = branch or _env("GITHUB_REF_NAME") or "main"
    token = token or _env("GITHUB_TOKEN", "GH_TOKEN")
    date = date or datetime.date.today().isoformat()
    report = {"ok": False, "urls": [], "error": None, "dir": None, "repo": repo}
    if not repo or not token:
        report["error"] = "مفيش GITHUB_REPOSITORY أو GITHUB_TOKEN - مفيش رفع للشرائح"
        log("HOST: %s" % report["error"])
        return [], report
    folder = "%s/%s" % (subdir.strip("/"), date)
    report["dir"] = folder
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
            payload = {"message": "carousel: شرائح %s" % date,
                       "content": body, "branch": branch}
            cur = http.get(api + rel, headers=headers,
                           params={"ref": branch}, timeout=30)
            if getattr(cur, "status_code", 0) == 200:
                payload["sha"] = (cur.json() or {}).get("sha")
            r = http.put(api + rel, headers=headers, json=payload, timeout=60)
            if getattr(r, "status_code", 0) >= 400:
                report["error"] = "رفع %s فشل: HTTP %s %s" % (
                    name, getattr(r, "status_code", "?"), str(r.text)[:200])
                log("HOST: %s" % report["error"])
                return [], report
        except Exception as e:
            report["error"] = "رفع %s وقع: %r" % (name, e)
            log("HOST: %s" % report["error"])
            return [], report
        urls.append(RAW % (repo, branch, rel))
    report["urls"] = urls
    report["ok"] = len(urls) == len(paths) and bool(urls)
    log("HOST: %d شريحة مرفوعة على %s" % (len(urls), folder))
    return urls, report
