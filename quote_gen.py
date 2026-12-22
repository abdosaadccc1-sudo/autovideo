#!/usr/bin/env python3
import os
import sys
import random
import requests
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
import arabic_reshaper
from bidi.algorithm import get_display

BASE = os.path.dirname(os.path.abspath(__file__))
WORK = os.path.join(BASE, "work", "quotes")
os.makedirs(WORK, exist_ok=True)

import json
CFG = json.load(open(os.path.join(BASE, "config.json"), encoding="utf-8"))
GEMINI_KEY = CFG.get("gemini_key")
GEMINI_MODEL = CFG.get("gemini_model", "gemini-3.6-flash")

def _get_quote_raw(topic=None):
    prompt = f"اكتب حكمة أو قول مؤثر وقصير جداً (بحد أقصى 15 كلمة) باللغة العربية الفصحى يناسب موضوع: {topic or 'الحياة والنجاح'}. أعد النص فقط بدون أي إضافات أو علامات تنصيص."
    models = [GEMINI_MODEL] + list(CFG.get("gemini_fallbacks") or [])
    last_err = None
    for model in models:
        try:
            url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
            headers = {"x-goog-api-key": GEMINI_KEY}
            body = {"contents": [{"parts": [{"text": prompt}]}]}
            r = requests.post(url, headers=headers, json=body, timeout=60)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            import json as _j, re
            t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
            try:
                o = _j.loads(t)
                if isinstance(o, dict):
                    t = str(o.get("quote") or o.get("text") or o.get("hikma") or next(iter(o.values()), ""))
                elif isinstance(o, list) and o:
                    t = str(o[0])
                elif isinstance(o, str):
                    t = o
            except Exception:
                pass
            t = t.strip().strip('"').strip("'").strip("«»").strip()
            if len(t) < 5:
                raise ValueError("quote too short")
            return t
        except Exception as e:
            last_err = e
            print(f"Gemini model {model} failed: {e}", file=sys.stderr)
            continue
    print("All Gemini models failed, using fallback quote.", file=sys.stderr)
    return "الحكمة نور يضيء درب النجاح"

def _qnorm(t):
    import re
    t = re.sub(r"[\u064B-\u0652\u0640]", "", t or "")
    return re.sub(r"[^\w]", "", t)

def _get_quote(topic=None):
    import json, os, random
    base = os.path.dirname(os.path.abspath(__file__))
    up = os.path.join(base, "quotes_used.json")
    try:
        used = json.load(open(up, encoding="utf-8"))
    except Exception:
        used = []
    seen = set(_qnorm(u) for u in used)
    FIXED = "الحكمة نور يضيء درب النجاح"
    q = None
    for i in range(3):
        t = topic if i == 0 else "%s (رقم %d)" % (topic or "الحياة", random.randint(1, 99999))
        c = _get_quote_raw(t)
        if c and c.strip() != FIXED and _qnorm(c) not in seen:
            q = c.strip()
            break
    if not q:
        try:
            bk = json.load(open(os.path.join(base, "quotes_backup.json"), encoding="utf-8"))
        except Exception:
            bk = []
        pool = [b for b in bk if _qnorm(b) not in seen] or bk
        q = random.choice(pool) if pool else FIXED
        print("استخدمت حكمة احتياطية", file=sys.stderr)
    used.append(q)
    try:
        json.dump(used[-500:], open(up, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    except Exception:
        pass
    return q

def _find_font():
    import glob
    c = [os.path.expanduser("~/autovideo/font.ttf")]
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    for f in c:
        if os.path.exists(f):
            return f
    return "/system/fonts/DroidSansArabic.ttf"

def make_image(quote, out_path):
    import quote_lib
    quote_lib.render_pil(quote, out=out_path)
    print(f"✅ تم إنشاء الصورة: {out_path}")
    return out_path




if __name__ == "__main__":
    topic = sys.argv[1] if len(sys.argv) > 1 else "الحياة"
    quote = _get_quote(topic)
    print("الحكمة:", quote)
    out = os.path.join(WORK, "quote_" + str(int(__import__("time").time())) + ".jpg")
    make_image(quote, out)
    print("OUTPUT:", out)
