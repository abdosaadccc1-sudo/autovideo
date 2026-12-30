#!/usr/bin/env python3
"""تسليم فيديو TikTok إلى Inbox Draft من الموبايل (Termux).

الفيديو النهائي بيتحط في مجلد، والسكربت بينشر أحدث واحد لسه ما اتنشرش،
يرفع كمسودة إلى صندوق الوارد فقط، وبيسجّل النتيجة في tiktok_posts.jsonl.

  python -m autovideo.publish.tiktok_post ~/autovideo/outbox
  python -m autovideo.publish.tiktok_post ~/autovideo/outbox/final.mp4

الوصف: ملف نصي جنب الفيديو بنفس الاسم (.txt) لو موجود، وإلا اسم الملف.
النشر العام محظور في AutoVideo؛ المستخدم يراجع المسودة وينشرها يدويًا من التطبيق.

أكواد الخروج: 0 اتنشر أو مفيش حاجة تنشر، 1 TikTok رفض، 75 النتيجة غير مؤكدة.
"""
import json
import os
import re
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(HERE))
CLI = os.path.join(HERE, "tiktok_cli.py")
LOG = os.path.join(ROOT, "tiktok_posts.jsonl")
STATE = os.path.join(ROOT, "tiktok_posted.json")
VIDEO_EXT = (".mp4", ".mov", ".webm")


def _load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _save(path, data):
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except OSError as e:
        print("⚠️ تعذر حفظ الحالة: %r" % (e,), flush=True)


def newest_video(target):
    """مسار الفيديو: ملف مباشرة، أو أحدث فيديو في مجلد."""
    if os.path.isfile(target):
        return target
    if not os.path.isdir(target):
        return None
    best, best_t = None, -1.0
    for name in os.listdir(target):
        if not name.lower().endswith(VIDEO_EXT):
            continue
        p = os.path.join(target, name)
        if not os.path.isfile(p):
            continue
        try:
            t = os.path.getmtime(p)
        except OSError:
            continue
        if t > best_t:
            best, best_t = p, t
    return best


def video_key(path):
    try:
        return "%s:%d" % (os.path.basename(path), os.path.getsize(path))
    except OSError:
        return os.path.basename(path)


def desc_file(path):
    """ملف وصف جنب الفيديو، وإلا اسم الفيديو نفسه."""
    cand = os.path.splitext(path)[0] + ".txt"
    if os.path.isfile(cand):
        return cand
    tmp = os.path.join(ROOT, "tiktok_desc.txt")
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(os.path.splitext(os.path.basename(path))[0][:150])
        return tmp
    except OSError:
        return None


def post(path):
    """يرفع Inbox Draft فقط ويرجع (result, rc, publish_id, tail)."""
    env = dict(os.environ)
    env.pop("TIKTOK_DIRECT_POST", None)
    args = [sys.executable, "-u", CLI, path]
    d = desc_file(path)
    if d:
        args.append(d)
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=3600, env=env)
    except subprocess.TimeoutExpired:
        return "uncertain", 75, None, "timeout after 3600s"
    except OSError as e:
        return "rejected", 1, None, repr(e)[:200]
    out = (p.stdout or "") + (p.stderr or "")
    m = re.search(r"publish_id:\s*(\S+)", out)
    pid = m.group(1) if m else None
    if p.returncode == 0 and pid:
        return "draft", 0, pid, out.strip()[-300:]
    if p.returncode == 0 and not pid:
        return "uncertain", 75, None, "exit 0 without publish_id: upload result unknown"
    if p.returncode == 75:
        return "uncertain", 75, pid, out.strip()[-300:]
    return "rejected", 1, pid, out.strip()[-300:]


def main(argv):
    if len(argv) not in (2, 3):
        print(__doc__)
        return 2
    target = argv[1]
    video = newest_video(target)
    if not video:
        print("مفيش فيديو في: %s" % target, flush=True)
        return 0
    posted = _load(STATE, {})
    if not isinstance(posted, dict):
        posted = {}
    key = video_key(video)
    if key in posted:
        print("اتنشر قبل كده: %s (%s)" % (os.path.basename(video),
                                         posted[key].get("publish_id")), flush=True)
        return 0
    print("📤 TikTok: %s" % os.path.basename(video), flush=True)
    result, rc, pid, tail = post(video)
    entry = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "video": os.path.basename(video),
             "key": key, "result": result, "publish_id": pid, "rc": rc}
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except OSError as e:
        print("⚠️ تعذر الكتابة في السجل: %r" % (e,), flush=True)
    if result == "draft":
        posted[key] = {"ts": entry["ts"], "draft_id": pid, "status": "inbox_draft"}
        _save(STATE, posted)
        print("✅ TikTok: المسودة اتسلّمت للإنبوكس؛ النشر العام يدوي من التطبيق (%s)" % (pid or ""), flush=True)
    elif result == "uncertain":
        print("⚠️ TikTok: النتيجة غير مؤكدة، مش هيعيد لوحده. %s" % tail, flush=True)
    else:
        print("❌ TikTok رفض: %s" % tail, flush=True)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv))
