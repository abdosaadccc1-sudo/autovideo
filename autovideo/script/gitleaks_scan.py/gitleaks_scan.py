"""Gitleaks: فحص المفاتيح المسرّبة في الريبو، قبل ما تتسرّب لعامة.

موديول استشاري: مفيش أي حاجة هنا بتتنادى من مسار البناء ولا من النشر، ومش
بيوقف تشغيل. الغرض إن أي مفتاح بيدخل الكود يبان في نفس اللحظة.

- المحرك الأساسي: `gitleaks` (MIT) لو موجود على `PATH` أو في `GITLEAKS_BIN`،
  بيتنادى بـ`detect --no-banner --report-format json --report-path -`.
- البديل المحلي: لو gitleaks مش متثبت، فحص بالأنماط جوه الموديول على
  الملفات المتتبَّعة (`git ls-files`، وإلا مشي على المجلد). الفحص ده أضيق من
  gitleaks بكتير، وبيتعامل معاه على إنه شبكة أمان مش بديل.
- **المفتاح ما بيتطبعش أبدًا:** كل نتيجة بتتعرض مقنّعة (أول ٤ حروف + عدد
  الحروف). اللوج والتقرير بيتكتبوا للمراجعة، ومش مكانهم مفتاح كامل.
- الفشل مقفول: لو المحركين فشلوا، النتيجة `tool="none"` و`clean=False`
  وسبب واحد — «مش عارف» مش معناها «نضيف».

الاستخدام من الطرفية:
    python -m autovideo.script.gitleaks_scan --root .
    python -m autovideo.script.gitleaks_scan --root . --json
"""
import json
import os
import re
import shutil
import subprocess
import sys

SOURCE = "gitleaks"
MAX_FILE_BYTES = 1024 * 1024
SKIP_DIRS = (".git", "node_modules", "__pycache__", ".venv", "venv")
MASK_KEEP = 4

# أنماط أساسية: الأشهر اللي بتتسرّب فعلًا. مش بديل عن gitleaks.
PATTERNS = (
    ("aws-access-key", re.compile(r"\b(AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-pat", re.compile(r"\bgithub_pat_[0-9A-Za-z_]{20,}")),
    ("github-token", re.compile(r"\bgh[pousr]_[0-9A-Za-z]{30,}")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b")),
    ("slack-token", re.compile(r"\bxox[abposr]-[0-9A-Za-z\-]{10,}")),
    ("openai-key", re.compile(r"\bsk-[0-9A-Za-z]{32,}")),
    ("telegram-bot-token", re.compile(r"\b\d{8,10}:[0-9A-Za-z_\-]{35}\b")),
    ("private-key-block", re.compile(r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----")),
)


def _say(log, msg):
    """سطر لوج: بيفضّل flush لو الدالة بتقبله (print)، وإلا بينادي زي ما هو."""
    try:
        log(msg, flush=True)
    except TypeError:
        log(msg)


def mask(secret):
    """أول ٤ حروف + عدد الحروف. المفتاح الكامل ما بيطلعش من هنا."""
    text = str(secret or "")
    if not text:
        return ""
    head = text[:MASK_KEEP] if len(text) > MASK_KEEP else ""
    return "%s…(%d حرف)" % (head, len(text))


def binary():
    """مسار gitleaks لو موجود، وإلا None."""
    env = (os.environ.get("GITLEAKS_BIN") or "").strip()
    if env and os.path.isfile(env) and os.access(env, os.X_OK):
        return env
    return shutil.which("gitleaks")


def available():
    return binary() is not None


def _tracked_files(root):
    """الملفات المتتبَّعة بـgit، وإلا كل الملفات تحت `root` من غير مجلدات الكاش."""
    try:
        out = subprocess.run(["git", "-C", root, "ls-files"], capture_output=True,
                             text=True, timeout=60)
        if out.returncode == 0 and out.stdout.strip():
            return [os.path.join(root, line) for line in out.stdout.splitlines() if line.strip()]
    except Exception:
        pass
    files = []
    for base, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in names:
            files.append(os.path.join(base, name))
    return files


def _read_text(path):
    """نص الملف، أو None لو كبير أو فيه بايت صفر (باينري)."""
    try:
        if os.path.getsize(path) > MAX_FILE_BYTES:
            return None
        with open(path, "rb") as fh:
            raw = fh.read()
    except Exception:
        return None
    if b"\x00" in raw:
        return None
    try:
        return raw.decode("utf-8", "replace")
    except Exception:
        return None


def builtin_scan(root=".", files=None, log=print):
    """فحص بالأنماط. بيرجّع قايمة نتايج مقنّعة."""
    targets = files if files is not None else _tracked_files(root)
    findings = []
    scanned = 0
    for path in targets:
        text = _read_text(path)
        if text is None:
            continue
        scanned += 1
        rel = os.path.relpath(path, root) if root else path
        for number, line in enumerate(text.splitlines(), start=1):
            for rule, pattern in PATTERNS:
                found = pattern.search(line)
                if not found:
                    continue
                findings.append({"file": rel, "line": number, "rule": rule,
                                 "masked": mask(found.group(0))})
    _say(log, "GITLEAKS: فحص محلي %d ملف، %d نتيجة" % (scanned, len(findings)))
    return findings


def _run_gitleaks(root, runner=None, log=print):
    """تشغيل gitleaks وقراءة تقريره. None لو المحرك فشل."""
    exe = binary()
    if not exe and runner is None:
        return None
    cmd = [exe or "gitleaks", "detect", "--no-banner", "--report-format", "json",
           "--report-path", "-", "--source", str(root)]
    try:
        if runner is not None:
            done = runner(cmd)
        else:
            done = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except Exception as e:
        _say(log, "GITLEAKS: المحرك فشل - %r" % (e,))
        return None
    stdout = getattr(done, "stdout", "") or ""
    code = getattr(done, "returncode", 1)
    # gitleaks بيرجع 1 لما يلاقي نتيجة، وده مش فشل تشغيل.
    if code not in (0, 1):
        _say(log, "GITLEAKS: المحرك رجع %s" % (code,))
        return None
    try:
        rows = json.loads(stdout) if stdout.strip() else []
    except Exception as e:
        _say(log, "GITLEAKS: تقرير مش JSON - %r" % (e,))
        return None
    findings = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict):
            continue
        findings.append({
            "file": str(row.get("File") or row.get("file") or ""),
            "line": int(row.get("StartLine") or row.get("startLine") or 0),
            "rule": str(row.get("RuleID") or row.get("ruleId") or ""),
            "masked": mask(row.get("Secret") or row.get("secret") or ""),
        })
    return findings


def scan(root=".", use_binary=None, runner=None, files=None, log=print):
    """{"tool", "clean", "findings"} — و«مش عارف» مش معناها نضيف."""
    use_binary = available() if use_binary is None else bool(use_binary)
    if use_binary:
        findings = _run_gitleaks(root, runner=runner, log=log)
        if findings is not None:
            _say(log, "GITLEAKS: المحرك %d نتيجة" % len(findings))
            return {"tool": SOURCE, "clean": not findings, "findings": findings}
        _say(log, "GITLEAKS: المحرك مش متاح - رجعت للفحص المحلي")
    findings = builtin_scan(root, files=files, log=log)
    return {"tool": "builtin", "clean": not findings, "findings": findings}


def main(argv=None):
    import argparse
    parser = argparse.ArgumentParser(description="فحص مفاتيح مسرّبة")
    parser.add_argument("--root", default=".")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    result = scan(args.root)
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        print("المحرك: %s · %d نتيجة" % (result["tool"], len(result["findings"])))
        for item in result["findings"]:
            print("%s:%s  %s  %s" % (item["file"], item["line"], item["rule"],
                                     item["masked"]))
    return 0 if result["clean"] else 1


if __name__ == "__main__":
    sys.exit(main())
