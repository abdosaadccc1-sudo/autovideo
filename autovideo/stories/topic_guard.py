"""حارس تكرار الموضوع: الحلقة مايبدأش لو الموضوع اتعمل قبل كده.

عبود (٢٨ ديسمبر ٢٠٢٦): «غير الأبرص والأعمى، عملناه قبل كده، ليه بتكرر» —
فبقى فيه فحص قبل أي حلقة على:
  - `state.json` -> `attempted_topics` (المواضيع اللي المحرك جرّبها)
  - `history.json` -> عناوين كل اللي اتنشر فعلًا

المقارنة على الكلمات الدالة بعد شيل التشكيل وعلامات الترقيم وكلمات الوصل.
"""
import json
import os
import re

from autovideo import config
from autovideo.stories import scriptdoc

_DIAC = re.compile("[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\u0640]")
_PUNCT = re.compile(r"[^\w\s]|_", re.UNICODE)
STOP = set("""في من على الى عن مع هذا هذه ذلك التي الذي الذين كان كانت
قصة قصه حكايه حكاية درس عبره سر اسرار لغز ماذا كيف لماذا هل ثم قد كل
الله عز وجل سبحانه تعالي صلي عليه وسلم رضي عنه""".split())


def _norm(text):
    t = _DIAC.sub("", str(text or ""))
    t = (t.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
          .replace("ى", "ي").replace("ة", "ه").replace("ؤ", "و").replace("ئ", "ي"))
    t = _PUNCT.sub(" ", t)
    return re.sub(r"\s+", " ", t).strip()


def _tokens(text):
    out = []
    for w in _norm(text).split():
        if len(w) < 3 or w in STOP:
            continue
        # جذع خفيف: شيل السوابق الشائعة
        for pre in ("وال", "بال", "كال", "فال", "ال"):
            if w.startswith(pre) and len(w) - len(pre) >= 3:
                w = w[len(pre):]
                break
        out.append(w)
    return out


def _similar(a, b):
    """تشابه على الكلمات الدالة: نسبة المشترك من الأصغر."""
    ta, tb = set(_tokens(a)), set(_tokens(b))
    if not ta or not tb:
        return 0.0
    inter = ta & tb
    return len(inter) / float(min(len(ta), len(tb)))


# مواضيع اتنشرت فعلًا ومش موجودة في history.json (عبود أكدها بنفسه):
# «الأبرص والأعمى» اتكرر ورفضه، و«صاحب الجنتين» اتنشر على يوتيوب ٢٦ ديسمبر.
EXTRA_KNOWN = (
    ("الأقرع والأبرص والأعمى", "عبود: اتعمل قبل كده"),
    ("قصة صاحب الجنتين", "يوتيوب ٢٦ ديسمبر ٢٠٢٦"),
    ("فتية ناموا ٣٠٩ سنين", "history.json"),
)


def known_topics(cfg=None):
    """[(العنوان، المصدر)] من الحالة والتاريخ."""
    cfg = config.CFG if cfg is None else cfg
    base = str(getattr(config, "BASE", ".") or ".")
    out = []
    st_path = os.path.join(base, "state.json")
    try:
        with open(st_path, encoding="utf-8") as f:
            st = json.load(f)
        for t in (st.get("attempted_topics") or []):
            out.append((str(t), "state.json"))
    except Exception:
        pass
    h_path = os.path.join(base, "history.json")
    try:
        with open(h_path, encoding="utf-8") as f:
            rows = json.load(f)
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict):
                t = r.get("title") or r.get("topic") or ""
                if t:
                    out.append((str(t), "history.json"))
    except Exception:
        pass
    for t, src in EXTRA_KNOWN:
        out.append((t, src))
    return out


def find_repeat(title, cfg=None, threshold=0.6):
    """أقرب عنوان متكرر، أو None."""
    best, best_score = None, 0.0
    for other, src in known_topics(cfg):
        sc = _similar(title, other)
        if sc > best_score:
            best, best_score = (other, src), sc
    if best and best_score >= threshold:
        return best[0], best[1], round(best_score, 2)
    return None


def assert_new(title, cfg=None, log=print):
    """بيرمي StoryBlocked لو الموضوع اتكرر."""
    hit = find_repeat(title, cfg)
    if hit:
        other, src, score = hit
        raise scriptdoc.StoryBlocked(
            "الموضوع ده اتعمل قبل كده (تشابه %.2f): «%s» — مصدره %s" % (score, other, src))
    log("TOPIC: جديد - مفيش تكرار في السجل")
    return True
