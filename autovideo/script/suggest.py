"""اقتراحات بحث الناس: بناخد منها إشارة للموضوع بدل العشوائية.

ليه: `topics.pick_area` بيدّي الكاتب مجال عشوائي، والكاتب بيخترع الموضوع بنفسه.
النتيجة إننا بنكتب في مواضيع مالناش دليل إن حد بيدوّر عليها. جوجل بتكمّل جملة
البحث بالناس اللي بيكتبوها فعلًا، فلو سألناها عن مجال من مجالاتنا رجّعتلنا
صياغات حقيقية للبحث. بناخد منها ٢–٣ ونحطها جنب المجال في البرومبت، والكاتب
لسه هو اللي بيصوغ الموضوع النهائي.

حدود مقصودة:
- **best-effort**: أي فشل شبكة أو رد غريب بيرجع "" والنص القديم يفضل زي ما هو.
- **نفس العائلات بس**: البذرة هي مجال من `topics.DEFAULT_TOPIC_AREAS`، مفيش
  بذرة جديدة ولا عائلة جديدة.
- **حارس الدقة الشرعية**: أي اقتراح فيه إشارة لفتوى أو مسألة خلافية بيتشال،
  وكذلك أي حاجة اتكتبت قبل كده.
"""
import json
import os
import re
import urllib.parse
import urllib.request

from autovideo.media.text import strip_tashkeel
from autovideo.script import topics

# نهاية الطلب: نفس اللي بيستخدمه متصفح فايرفوكس، بيرجع JSON نضيف من غير JSONP.
ENDPOINT = "https://suggestqueries.google.com/complete/search"
TIMEOUT = 4

# حارس الدقة الشرعية: كلمات بتخلي الاقتراح فتوى أو مسألة خلافية -> يتشال.
BLOCKED = (
    "فتوى", "يجوز", "جائز", "حرام", "حلال", "طلاق", "مذاهب",
    "خلاف", "خلافية", "تكفير", "بدعة", "الروافض", "الشيعة",
    "الوهابية", "شتيمة",
)

# السوابق اللي بتتلزق على الكلمة: «الطلاق» لازم تتقري «طلاق»، لكن «إطلاق»
# مالهاش علاقة، فبنشيل السوابق دي بس.
_PREFIXES = ("وال", "بال", "فال", "كال", "لل", "ال", "و", "ف", "ب", "ك", "ل")

MAX_ITEMS = 3
MAX_CHARS = 70
MIN_WORDS = 2
MAX_WORDS = 8


def _key(text):
    """مفتاح مقارنة: من غير تشكيل ولا فروق رسم، زي topics.topic_key."""
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(text or ""))
    t = strip_tashkeel(t)
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", t).strip()


def _strip_prefix(tok):
    for pre in _PREFIXES:
        if tok.startswith(pre) and len(tok) > len(pre) + 1:
            return tok[len(pre):]
    return tok


def blocked(text):
    """الاقتراح ده فتوى/مسألة خلافية؟ مطابقة كلمة كاملة، مش جوه كلمة أطول."""
    words = {_key(b) for b in BLOCKED}
    return any(_strip_prefix(tok) in words for tok in _key(text).split())


def clean(items, used=()):
    """تنقية رد جوجل: طول معقول، من غير فتاوى، ومن غير تكرار أو مواضيع قديمة."""
    out = []
    seen = set()
    for raw in items or []:
        t = " ".join(str(raw or "").split())
        words = len(t.split())
        if not t or len(t) > MAX_CHARS or words < MIN_WORDS or words > MAX_WORDS:
            continue
        if blocked(t):
            continue
        k = _key(t)
        if not k or k in seen:
            continue
        if topics.is_repeat(t, used):
            continue
        seen.add(k)
        out.append(t)
        if len(out) >= MAX_ITEMS:
            break
    return out


def fetch(seed, hl="ar", gl="EG", timeout=TIMEOUT, opener=None):
    """رد جوجل على البذرة: قايمة نصوص. أي فشل -> قايمة فاضية."""
    # مفتاح إيقاف: الاختبارات بتقفله عشان مايحصلش نداء شبكة حقيقي.
    if os.environ.get("AV_NO_TOPIC_SEARCH") == "1":
        return []
    q = str(seed or "").strip()
    if not q:
        return []
    url = ENDPOINT + "?" + urllib.parse.urlencode(
        {"client": "firefox", "hl": hl, "gl": gl, "q": q})
    open_fn = opener or urllib.request.urlopen
    try:
        with open_fn(url, timeout=timeout) as resp:
            raw = resp.read()
        data = json.loads(raw.decode("utf-8", "replace"))
    except Exception:
        return []
    if not isinstance(data, list) or len(data) < 2:
        return []
    items = data[1]
    if not isinstance(items, list):
        return []
    return [x for x in items if isinstance(x, str)]


def hint(area, used=(), fetch_fn=None):
    """اقتراحات جاهزة للبرومبت، مفصولة بفاصلة. فاضي لو مفيش حاجة صالحة."""
    if not str(area or "").strip():
        return ""
    try:
        items = (fetch_fn or fetch)(area)
    except Exception:
        return ""
    return "، ".join(clean(items, used=used))
