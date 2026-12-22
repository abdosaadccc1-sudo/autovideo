# quote_lib.py - مكتبة الحكم والخلفيات (تُستخدم من النافذة ومن الجدولة)
import os, json, base64, time, random, zlib, struct, re, unicodedata, glob
from urllib.parse import urlparse, parse_qs

BASE = os.path.dirname(os.path.abspath(__file__))
BG = os.path.join(BASE, "quote_bgs")
OUT = os.path.join(BASE, "quote_out")
QF = os.path.join(BASE, "quotes.json")
SF = os.path.join(BG, "styles.json")
EXT = (".jpg", ".jpeg", ".png")
os.makedirs(BG, exist_ok=True)

def _rj(p, d):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d
def _wj(p, o):
    json.dump(o, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

def list_bgs(): return sorted(f for f in os.listdir(BG) if f.lower().endswith(EXT))
def list_quotes(): return [q for q in _rj(QF, []) if isinstance(q, str) and q.strip()]
def get_styles(): return _rj(SF, {})

def clean_text(t):
    t = unicodedata.normalize("NFKC", t or "")
    t = re.sub(r"[​-‏‪-‮﻿�]", "", t)
    t = re.sub(r"[ \t]+", " ", t)
    return "\n".join(l.strip() for l in t.splitlines()).strip()

BUILTIN = ["من جدّ وجد ومن زرع حصد", "الصبر مفتاح الفرج", "خير الكلام ما قلّ ودلّ",
           "لا تؤجّل عمل اليوم إلى الغد", "القناعة كنز لا يفنى", "اطلب العلم من المهد إلى اللحد"]

def _gemini():
    try:
        import auto_video_candidate as A, requests as R
        keys = [v for k, v in A.CFG.items() if "gemini" in k.lower() and isinstance(v, str) and len(v) > 20]
        if not keys: return None
        r = R.post("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent?key=%s" % (A.GEMINI_MODEL, keys[0]),
                   json={"contents": [{"parts": [{"text": "اكتب حكمة قصيرة مؤثرة بالعربية الفصحى (سطرين كحد أقصى) بدون ترقيم ولا علامات تنصيص. الحكمة فقط. رقم عشوائي: %d" % random.randint(1, 99999)}]}]}, timeout=30)
        return clean_text(r.json()["candidates"][0]["content"]["parts"][0]["text"]).strip('"«»')
    except Exception:
        return None

def pick_quote():
    qs = list_quotes()
    if qs: return random.choice(qs), "list"
    g = _gemini()
    return (g, "gemini") if g else (random.choice(BUILTIN), "builtin")

def pick_bg():
    b = [x for x in list_bgs() if not x.startswith("plain_")]
    return random.choice(b) if b else None

def auto_pick():
    t, src = pick_quote(); b = pick_bg()
    return {"text": t, "bg": b, "source": src, "style": get_styles().get(b) if b else None}

# ---------- توليد خلفيات نظيفة (PNG بدون مكتبات) ----------
PAL = [("ليلي", "1c3b6b", "070d1f"), ("زيتي", "1f5a4a", "06201a"), ("عنابي", "6b1f3a", "1d0710"),
       ("بنفسجي", "4a2a7a", "140a26"), ("ذهبي", "7a5a2a", "24170a"), ("فحمي", "3a3f4a", "0d0f14"),
       ("رملي", "f3e7cf", "d9c49b"), ("سماوي", "dff1f7", "a9d3e3"), ("وردي", "f9e1e5", "e2adb9"),
       ("نعناعي", "e4f1dc", "b4d3a0"), ("تركواز", "1b7f86", "06282b"), ("غروب", "e08a4a", "5a1f2e")]

def _png(path, w, h, c1, c2):
    a = [int(c1[i:i+2], 16) for i in (0, 2, 4)]; b = [int(c2[i:i+2], 16) for i in (0, 2, 4)]
    cy = h * 0.42; rmax = ((w / 2) ** 2 + max(cy, h - cy) ** 2) ** .5
    dx2 = [(x - w / 2) ** 2 for x in range(w)]
    raw = bytearray()
    for y in range(h):
        dy2 = (y - cy) ** 2
        ts = [min(1.0, ((d + dy2) ** .5 / rmax) * 1.15) ** 1.3 for d in dx2]
        row = bytearray(3 * w)
        for ch in range(3):
            row[ch::3] = bytes([int(a[ch] + (b[ch] - a[ch]) * t) for t in ts])
        raw += b"\x00" + row
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) + \
          chunk(b"IDAT", zlib.compress(bytes(raw), 6)) + chunk(b"IEND", b"")
    open(path, "wb").write(png)

def gen_bgs():
    return 0  # معطّل: مفيش خلفيات سادة
    n = 0
    for i, (name, c1, c2) in enumerate(PAL):
        fp = os.path.join(BG, "plain_%02d_%s.png" % (i + 1, c1))
        if not os.path.exists(fp):
            _png(fp, 1080, 1080, c1, c2); n += 1
    return n

def fetch_photos(count=6):
    import urllib.request
    n = 0
    for _ in range(count):
        seed = random.randint(1, 10 ** 6)
        try:
            data = urllib.request.urlopen("https://picsum.photos/seed/%d/1080/1080?blur=2" % seed, timeout=40).read()
            if len(data) > 5000:
                open(os.path.join(BG, "photo_%d.jpg" % seed), "wb").write(data); n += 1
        except Exception:
            pass
    return n

# ---------- رسم بـ PIL (للجدولة/الاستخدام الخارجي) - اختياري ----------
def render_pil(text, bg=None, out=None, font=None):
    from PIL import Image, ImageDraw, ImageFont, ImageStat
    bg = bg or pick_bg()
    if not bg:
        raise RuntimeError("مفيش خلفيات في quote_bgs (غير السادة)")
    text = clean_text(text)
    im = Image.open(os.path.join(BG, bg)).convert("RGB")
    s = min(im.size); im = im.crop(((im.width - s) // 2, (im.height - s) // 2, (im.width + s) // 2, (im.height + s) // 2)).resize((1080, 1080))
    lum = sum(ImageStat.Stat(im.convert("L")).mean) / 255
    dark_text = lum > 0.55
    st = get_styles().get(bg) or {}
    col = st.get("color") or ("#1b1b1b" if dark_text else "#ffffff")
    ov = int(st.get("ov", 8 if dark_text else 35)) / 100
    ovc = (255, 255, 255) if dark_text else (0, 0, 0)
    im = Image.blend(im, Image.new("RGB", im.size, ovc), ov)
    fonts = [f for pat in ("NotoNaskhArabic*Bold*", "NotoNaskhArabic*", "NotoSansArabic*Bold*", "NotoSansArabic*", "*Arabic*", "DroidSansArabic*")
             for f in glob.glob("/system/fonts/" + pat + ".ttf") + glob.glob("/usr/share/fonts/**/" + pat + ".ttf", recursive=True)]
    _pf = font or os.path.join(BASE, "fonts", "Amiri-Bold.ttf")
    if os.path.isfile(_pf): fonts = [_pf] + fonts
    try:
        from PIL import features as _ft
        _raqm = _ft.check("raqm")
    except Exception:
        _raqm = False
    KW = {"direction": "rtl", "language": "ar"} if _raqm else {}
    def sh(t):
        if _raqm: return t  # raqm بيعمل الاتجاه والتشكيل لوحده
        import arabic_reshaper
        try: from bidi import get_display
        except ImportError: from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(t))
    d = ImageDraw.Draw(im); size = int(st.get("size", 64)) * 1
    while True:
        F = ImageFont.truetype(fonts[0], size) if fonts else ImageFont.load_default()
        lines = []
        for para in text.split("\n"):
            cur = ""
            for w in para.split(" "):
                n = (cur + " " + w).strip()
                if F.getlength(sh(n), **KW) > 860 and cur: lines.append(cur); cur = w
                else: cur = n
            lines.append(cur)
        if len(lines) * size * 1.65 <= 820 or size <= 28: break
        size -= 2
    lh = size * 1.65; y = 540 - (len(lines) - 1) * lh / 2
    for l in lines:
        d.text((540, y), sh(l), font=F, fill=col, anchor="mm", **KW); y += lh
    out = out or os.path.join(OUT, "quote_%d.jpg" % int(time.time())); os.makedirs(OUT, exist_ok=True)
    im.save(out, quality=92); return out

# ---------- الكابشن + حسابات التواصل ----------
SOCF = os.path.join(BASE, "quote_social.json")
SOC = {"name": "تعلم واكتشف",
       "tiktok": "https://www.tiktok.com/@ahmeedsaad25",
       "instagram": "https://www.instagram.com/lfth5538",
       "youtube": "https://youtube.com/@abdosaad-u3c",
       "facebook": "https://www.facebook.com/share/14wY9LCe5Sw/"}
CTA = ["شاركها مع من تحب 🤍", "احفظ المنشور لتعود إليه وقت الحاجة 📌", "علّق برأيك، وما الحكمة التي تؤمن بها؟ 💬",
       "أرسلها لشخص يحتاج هذه الكلمات اليوم 🌿", "حكمة تستحق التأمل.. شاركنا رأيك 👇"]
TAGS = ["#حكمة", "#حكم_وأقوال", "#اقتباسات", "#كلام_من_ذهب", "#تطوير_الذات", "#تأمل", "#حكمة_اليوم", "#عبارات", "#خواطر", "#تعلم_واكتشف"]

def socials():
    d = dict(SOC); d.update(_rj(SOCF, {}))
    if not os.path.exists(SOCF): _wj(SOCF, d)
    return d

def _handle(u):
    return "@" + u.rstrip("/").split("@")[-1].split("/")[-1].split("?")[0] if "@" in u else "@" + u.rstrip("/").split("/")[-1].split("?")[0]

def build_caption(text, links=False):
    s = socials(); t = clean_text(text)
    tags = " ".join(TAGS[:4] + random.sample(TAGS[4:9], 4) + [TAGS[9]])
    out = "✨ %s\n\n%s\n\n📲 تابع %s على:\n🎵 تيك توك: %s\n📸 إنستجرام: %s\n▶️ يوتيوب: %s\n👍 فيسبوك: %s\n\n%s" % (
        t, random.choice(CTA), s["name"], _handle(s["tiktok"]), _handle(s["instagram"]), _handle(s["youtube"]), s["name"], tags)
    return out + ("\n\n" + links_block() if links else "")

def links_block():
    s = socials()
    return "🔗 الروابط:\nتيك توك: %s\nإنستجرام: %s\nيوتيوب: %s\nفيسبوك: %s" % (s["tiktok"], s["instagram"], s["youtube"], s["facebook"])

# ---------- نشر إنستجرام (مع سبب الفشل) ----------
def ig_photo(fp, caption):
    import requests as R
    from auto_video_candidate import CFG
    uid = CFG.get("ig_user_id"); tok = CFG.get("page_token") or CFG.get("fb_page_token")
    if not uid or not tok: return False, "بيانات إنستجرام (ig_user_id / page_token) غير موجودة"
    ver = str(CFG.get("ig_api_version") or "v20.0").strip(); ver = ver if ver.startswith("v") else "v" + ver
    gr = "https://graph.facebook.com/" + ver
    url, errs = None, []
    pid, ptok = CFG.get("fb_page_id"), CFG.get("fb_page_token")
    if pid and ptok:   # استضافة الصورة على صفحة فيسبوك (غير منشورة)
        try:
            r = R.post("%s/%s/photos" % (gr, pid), data={"published": "false", "access_token": ptok}, files={"source": open(fp, "rb")}, timeout=120)
            if r.ok:
                r2 = R.get("%s/%s" % (gr, r.json()["id"]), params={"fields": "images", "access_token": ptok}, timeout=40)
                url = r2.json()["images"][0]["source"]
            else: errs.append("استضافة FB: " + r.text[:120])
        except Exception as e: errs.append("استضافة FB: " + repr(e)[:80])
    if not url:
        try:
            r = R.post("https://catbox.moe/user/api.php", data={"reqtype": "fileupload"}, files={"fileToUpload": open(fp, "rb")}, timeout=60)
            if r.ok and r.text.startswith("http"): url = r.text.strip()
            else: errs.append("catbox: " + r.text[:80])
        except Exception as e: errs.append("catbox: " + repr(e)[:80])
    if not url: return False, "تعذر رفع الصورة لاستضافة مؤقتة | " + " | ".join(errs)
    try:
        r = R.post("%s/%s/media" % (gr, uid), data={"image_url": url, "caption": caption[:2150], "access_token": tok}, timeout=60)
        if not r.ok: return False, "إنشاء الحاوية: " + r.text[:200]
        cid = r.json()["id"]
        for _ in range(15):
            time.sleep(3)
            sc = R.get("%s/%s" % (gr, cid), params={"fields": "status_code,status", "access_token": tok}, timeout=30).json()
            if sc.get("status_code") == "FINISHED": break
            if sc.get("status_code") == "ERROR": return False, "معالجة الصورة: " + str(sc.get("status"))[:150]
        r = R.post("%s/%s/media_publish" % (gr, uid), data={"creation_id": cid, "access_token": tok}, timeout=60)
        return (True, r.json().get("id")) if r.ok else (False, "النشر: " + r.text[:200])
    except Exception as e:
        return False, repr(e)[:150]

# ---------- معالج الطلبات ----------
def _save_dataurl(durl, prefix, ext_default="jpg"):
    head, b64 = durl.split(",", 1)
    ext = "png" if "png" in head else "jpg"
    fp = os.path.join(BG, "%s_%d_%d.%s" % (prefix, int(time.time()), random.randint(100, 999), ext))
    open(fp, "wb").write(base64.b64decode(b64)); return fp

def handle(h, method):
    u = urlparse(h.path); p = u.path; q = parse_qs(u.query)
    try:
        if method == "GET":
            if p == "/api/qb/list":
                return h.send_json({"bgs": list_bgs(), "quotes": list_quotes(), "styles": get_styles()})
            if p == "/api/qb/img":
                n = os.path.basename(q.get("n", [""])[0]); fp = os.path.join(BG, n)
                if not n.lower().endswith(EXT) or not os.path.isfile(fp): return h.send_json({"error": "x"}, 404)
                return h.send_bytes(open(fp, "rb").read(), "image/png" if n.lower().endswith(".png") else "image/jpeg")
            if p == "/api/qb/auto": return h.send_json(auto_pick())
            if p == "/api/qb/caption": return h.send_json({"caption": build_caption(q.get("t", [""])[0])})
        else:
            d = h.read_body() or {}
            if p == "/api/qb/upload":
                fp = _save_dataurl(d["data"], "up"); return h.send_json({"ok": True, "name": os.path.basename(fp)})
            if p == "/api/qb/del":
                n = os.path.basename(d.get("n", "")); fp = os.path.join(BG, n)
                if os.path.isfile(fp) and n.lower().endswith(EXT): os.remove(fp)
                st = get_styles(); st.pop(n, None); _wj(SF, st); return h.send_json({"ok": True})
            if p == "/api/qb/gen": return h.send_json({"ok": True, "n": gen_bgs()})
            if p == "/api/qb/fetch": return h.send_json({"ok": True, "n": fetch_photos(min(int(d.get("count", 6)), 12))})
            if p == "/api/qb/style":
                st = get_styles(); st[os.path.basename(d["bg"])] = d["style"]; _wj(SF, st); return h.send_json({"ok": True})
            if p == "/api/qb/quote_add":
                qs = list_quotes(); t = clean_text(d.get("t", ""))
                added = 0
                for line in re.split(r"\n\s*\n", t) if "\n\n" in t else [t]:
                    line = line.strip()
                    if line and line not in qs: qs.append(line); added += 1
                _wj(QF, qs); return h.send_json({"ok": True, "n": added})
            if p == "/api/qb/quote_del":
                qs = list_quotes(); i = int(d.get("i", -1))
                if 0 <= i < len(qs): qs.pop(i)
                _wj(QF, qs); return h.send_json({"ok": True})
            if p == "/api/qb/publish":
                raw = base64.b64decode(d["img"].split(",", 1)[1]); os.makedirs(OUT, exist_ok=True)
                fp = os.path.join(OUT, "quote_%d.jpg" % int(time.time())); open(fp, "wb").write(raw)
                res = {"saved": fp}; cap = clean_text(d.get("caption", "")) or build_caption(d.get("text", ""))
                if d.get("fb"):
                    try:
                        import uploaders as U, io, contextlib
                        buf = io.StringIO()
                        with contextlib.redirect_stdout(buf):
                            ok = U.upload_facebook_photo({"quote_text": cap + "\n\n" + links_block()}, fp)
                        res["fb"] = "تم" if ok else "فشل: " + buf.getvalue().strip()[-150:]
                    except Exception as e: res["fb"] = "خطأ: " + repr(e)[:100]
                if d.get("ig"):
                    ok, m = ig_photo(fp, cap); res["ig"] = "تم" if ok else "فشل: " + str(m)
                return h.send_json({"ok": True, "res": res})
        return h.send_json({"error": "unknown"}, 404)
    except Exception as e:
        return h.send_json({"error": repr(e)[:150]}, 500)


def publish_quote_auto(plats=("fb", "ig")):
    """للجدولة: حكمة من القائمة + خلفية + رسم + كابشن + نشر. يرجع (status, note)"""
    try:
        import arabic_reshaper
        try: from bidi import get_display  # noqa
        except ImportError: from bidi.algorithm import get_display  # noqa
    except Exception:
        return "failed", "ثبّت: pip install arabic-reshaper python-bidi pillow"
    a = auto_pick()
    if not a["bg"]: return "failed", "لا توجد خلفيات في المعرض"
    fp = render_pil(a["text"], a["bg"]); cap = build_caption(a["text"]); msg = []
    if "fb" in plats:
        import uploaders as U, io, contextlib
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            ok = U.upload_facebook_photo({"quote_text": cap + "\n\n" + links_block()}, fp)
        msg.append("fb:" + ("تم" if ok else "فشل"))
    if "ig" in plats:
        ok, m = ig_photo(fp, cap); msg.append("ig:" + ("تم" if ok else "فشل " + str(m)[:80]))
    return ("done" if all("فشل" not in x for x in msg) else "failed"), " ".join(msg)
