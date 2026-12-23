"""مخرجات أي عملية ابن فشلت: تتحفظ في اللوج قبل ما الاستثناء يطلع.

الحالة اللي بيمنعها: adhkar شغّل reel_video بـcapture_output، العملية رجعت
كود 1، والاستثناء طلع من غير ولا سطر من stderr، فالسبب كان مستخبي تمامًا.
"""
import subprocess

LIMIT = 4000


def _tail(text, limit=LIMIT):
    """آخر جزء من الخرج كنص، و"" لو مفيش."""
    if text is None:
        return ""
    if isinstance(text, (bytes, bytearray)):
        text = bytes(text).decode("utf-8", "replace")
    text = str(text).strip()
    if not text:
        return ""
    return text if len(text) <= limit else "..." + text[-limit:]


def _cmd_text(cmd):
    if isinstance(cmd, (list, tuple)):
        return " ".join(str(c) for c in cmd)
    return str(cmd or "")


def describe(exc, label="", limit=LIMIT):
    """رسالة واحدة فيها الأمر وكود الخروج وآخر stdout وstderr."""
    parts = ["%s failed: exit %s"
             % (label or "child process", getattr(exc, "returncode", "?"))]
    cmd = _cmd_text(getattr(exc, "cmd", ""))
    if cmd:
        parts.append("command: " + cmd[:600])
    for name in ("stdout", "output", "stderr"):
        body = _tail(getattr(exc, name, None), limit)
        if body:
            parts.append("%s (last %d chars):\n%s" % (name, limit, body))
    return "\n".join(parts)


def log_failure(exc, label="", log=print, limit=LIMIT):
    """يطبع تفاصيل الفشل ويرجّعها، عشان اللي بيرمي يشوف السبب في اللوج."""
    msg = describe(exc, label, limit)
    try:
        log(msg)
    except Exception:
        print(msg)
    return msg


def run_checked(cmd, label="", log=print, runner=subprocess.run, limit=LIMIT,
                **kwargs):
    """subprocess.run بـcheck، ولو فشل بيطبع المخرجات قبل ما يرمي."""
    kwargs.setdefault("capture_output", True)
    kwargs.setdefault("text", True)
    try:
        return runner(cmd, check=True, **kwargs)
    except subprocess.CalledProcessError as e:
        log_failure(e, label, log=log, limit=limit)
        raise
