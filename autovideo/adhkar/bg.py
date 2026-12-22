"""خلفيات وتنسيق الأذكار (مستقل عن الاقتباسات)."""
import base64
import os
import random
import time
from urllib.parse import parse_qs, urlparse

from autovideo.quotes import lib as Q

BASE = Q.BASE
BG = os.path.join(BASE, "adhkar_bgs")
SF = os.path.join(BG, "styles.json")
CF = os.path.join(BG, "active.json")
EXT = (".jpg", ".jpeg", ".png")
os.makedirs(BG, exist_ok=True)


def list_bgs():
    return sorted(f for f in os.listdir(BG) if f.lower().endswith(EXT))


def get_styles():
    return Q._rj(SF, {})


def get_active():
    a = Q._rj(CF, {})
    return {"sel": a.get("sel"), "random": bool(a.get("random"))}


def pick_for_reel():
    """الخلفية اللي المستخدم اختارها، أو عشوائية لو مفعّل العشوائي."""
    b = list_bgs()
    if not b:
        return None, None
    a = get_active()
    n = a["sel"] if (a["sel"] in b and not a["random"]) else random.choice(b)
    return os.path.join(BG, n), get_styles().get(n)


def gen():
    n = 0
    for i, (name, c1, c2) in enumerate(Q.PAL):
        fp = os.path.join(BG, "plain_%02d_%s.png" % (i + 1, c1))
        if not os.path.exists(fp):
            Q._png(fp, 720, 1280, c1, c2)
            n += 1
    return n


def fetch(count=6, opener=None):
    if opener is None:
        import urllib.request

        def opener(url):
            return urllib.request.urlopen(url, timeout=40)

    n = 0
    for _ in range(count):
        seed = random.randint(1, 10 ** 6)
        try:
            with opener("https://picsum.photos/seed/%d/1080/1920?blur=2" % seed) as r:
                data = r.read()
            if len(data) > 5000:
                with open(os.path.join(BG, "photo_%d.jpg" % seed), "wb") as f:
                    f.write(data)
                n += 1
        except Exception:
            pass
    return n


def _save(durl):
    head, b64 = durl.split(",", 1)
    ext = "png" if "png" in head else "jpg"
    fp = os.path.join(BG, "up_%d_%d.%s" % (int(time.time()), random.randint(100, 999), ext))
    with open(fp, "wb") as f:
        f.write(base64.b64decode(b64))
    return fp


def handle(h, method):
    """موزّع مسارات /api/ab_* (نفس أسماء اللوحة القديمة)."""
    u = urlparse(h.path)
    p = u.path
    q = parse_qs(u.query)
    try:
        if method == "GET":
            if p == "/api/ab/list":
                return h.send_json({"bgs": list_bgs(), "styles": get_styles(),
                                    "active": get_active()})
            if p == "/api/ab/img":
                n = os.path.basename(q.get("n", [""])[0])
                fp = os.path.join(BG, n)
                if not n.lower().endswith(EXT) or not os.path.isfile(fp):
                    return h.send_json({"error": "x"}, 404)
                with open(fp, "rb") as f:
                    return h.send_bytes(f.read(),
                                        "image/png" if n.lower().endswith(".png")
                                        else "image/jpeg")
        else:
            d = h.read_body() or {}
            if p == "/api/ab/upload":
                return h.send_json({"ok": True, "name": os.path.basename(_save(d["data"]))})
            if p == "/api/ab/del":
                n = os.path.basename(d.get("n", ""))
                fp = os.path.join(BG, n)
                if os.path.isfile(fp) and n.lower().endswith(EXT):
                    os.remove(fp)
                st = get_styles()
                st.pop(n, None)
                Q._wj(SF, st)
                a = get_active()
                if a["sel"] == n:
                    Q._wj(CF, {"sel": None, "random": a["random"]})
                return h.send_json({"ok": True})
            if p == "/api/ab/gen":
                return h.send_json({"ok": True, "n": gen()})
            if p == "/api/ab/fetch":
                return h.send_json({"ok": True, "n": fetch(min(int(d.get("count", 6)), 12))})
            if p == "/api/ab/style":
                st = get_styles()
                st[os.path.basename(d["bg"])] = d["style"]
                Q._wj(SF, st)
                return h.send_json({"ok": True})
            if p == "/api/ab/active":
                Q._wj(CF, {"sel": os.path.basename(d.get("sel") or "") or None,
                           "random": bool(d.get("random"))})
                return h.send_json({"ok": True})
        return h.send_json({"error": "unknown"}, 404)
    except Exception as e:
        return h.send_json({"error": repr(e)[:150]}, 500)
