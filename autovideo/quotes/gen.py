"""توليد حكمة جديدة ورسم صورتها."""
import glob
import json
import os
import random
import re
import sys
import time

import requests

from autovideo import config
from autovideo.quotes import lib

WORK = os.path.join(config.BASE, "work", "quotes")
USED_FILE = os.path.join(config.BASE, "quotes_used.json")
BACKUP_FILE = os.path.join(config.BASE, "quotes_backup.json")
FIXED_QUOTE = "الحكمة نور يضيء درب النجاح"
PROMPT = ("اكتب حكمة أو قول مؤثر وقصير جداً (بحد أقصى 15 كلمة) باللغة العربية الفصحى "
          "يناسب موضوع: %s. أعد النص فقط بدون أي إضافات أو علامات تنصيص.")


def _quote_raw(topic=None, cfg=None, http=requests):
    """حكمة من Gemini كنص. بترجع حكمة ثابتة لو كل الموديلات فشلت."""
    cfg = config.CFG if cfg is None else cfg
    key = cfg.get("gemini_key")
    models = [cfg.get("gemini_model", "gemini-3.6-flash")]
    models += [m for m in (cfg.get("gemini_fallbacks") or []) if m not in models]
    prompt = PROMPT % (topic or "الحياة والنجاح")
    for model in models:
        try:
            r = http.post(
                "https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent" % model,
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": [{"text": prompt}]}]}, timeout=60)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            t = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
            try:
                o = json.loads(t)
                if isinstance(o, dict):
                    t = str(o.get("quote") or o.get("text") or o.get("hikma")
                            or next(iter(o.values()), ""))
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
            print("Gemini model %s failed: %s" % (model, e), file=sys.stderr)
            continue
    print("All Gemini models failed, using fallback quote.", file=sys.stderr)
    return FIXED_QUOTE


def _qnorm(t):
    t = re.sub(r"[\u064B-\u0652\u0640]", "", t or "")
    return re.sub(r"[^\w]", "", t)


def _get_quote(topic=None, cfg=None, http=requests, used_path=None, backup_path=None,
               attempts=3):
    """حكمة جديدة مش متكررة، مع سجل باللي اتنشر ونسخة احتياطية."""
    used_path = used_path or USED_FILE
    backup_path = backup_path or BACKUP_FILE
    used = lib._rj(used_path, [])
    seen = set(_qnorm(u) for u in used)

    q = None
    for i in range(attempts):
        t = topic if i == 0 else "%s (رقم %d)" % (topic or "الحياة", random.randint(1, 99999))
        c = _quote_raw(t, cfg, http)
        if c and c.strip() != FIXED_QUOTE and _qnorm(c) not in seen:
            q = c.strip()
            break
    if not q:
        bk = lib._rj(backup_path, [])
        pool = [b for b in bk if _qnorm(b) not in seen] or bk
        q = random.choice(pool) if pool else FIXED_QUOTE
        print("استخدمت حكمة احتياطية", file=sys.stderr)

    used.append(q)
    try:
        lib._wj(used_path, used[-500:])
    except Exception:
        pass
    return q


def _find_font():
    c = [os.path.join(config.BASE, "font.ttf")]
    c += sorted(glob.glob("/system/fonts/*Arabic*.ttf"))
    c += sorted(glob.glob("/system/fonts/*Naskh*.ttf"))
    for f in c:
        if os.path.exists(f):
            return f
    return "/system/fonts/DroidSansArabic.ttf"


def make_image(quote, out_path):
    """يرسم الحكمة على خلفية من معرض الاقتباسات."""
    lib.render_pil(quote, out=out_path)
    print("✅ تم إنشاء الصورة: %s" % out_path)
    return out_path


def main(argv=None, cfg=None, http=requests):
    a = sys.argv[1:] if argv is None else argv
    topic = a[0] if a else "الحياة"
    quote = _get_quote(topic, cfg, http)
    print("الحكمة:", quote)
    os.makedirs(WORK, exist_ok=True)
    out = os.path.join(WORK, "quote_%d.jpg" % int(time.time()))
    make_image(quote, out)
    print("OUTPUT:", out)
    return out


if __name__ == "__main__":
    main()
