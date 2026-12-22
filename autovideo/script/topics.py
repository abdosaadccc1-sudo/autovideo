"""اختيار الموضوع: مجالات متنوعة، وصيغ سرد، ومنع التكرار.

المجالات الافتراضية إسلامية. تقدر تغيّرها من غير كود: حط ملف topics.json
في جذر المشروع فيه قايمة نصوص، ولو الملف مش موجود أو فاضي أو مش قايمة نصوص
بنرجع للقايمة الافتراضية من غير ما نرمي خطأ.
"""
import json
import os
import random
import re

from autovideo import config
from autovideo.media.text import strip_tashkeel

TOPICS_FILE = os.path.join(config.BASE, "topics.json")

DEFAULT_TOPIC_AREAS = [
    "قصص الأنبياء", "قصص الصحابة", "قصص القرآن وأخبار الأمم السابقة",
    "معجزات النبي ﷺ", "السيرة النبوية", "التاريخ الإسلامي والفتوحات",
    "علماء وأئمة", "أشراط الساعة والغيبيات", "العقيدة وأركان الإيمان",
    "فقه العبادات مبسط", "أخلاق النبي ﷺ وسلوكه", "إعجاز القرآن واللغة العربية",
    "أذكار وأدعية وأثرها", "قصص التابعين والصالحين", "أحكام ومعاملات يومية"]

# الاسم القديم لسه شغال عشان أي كود قديم بيقرأه.
TOPIC_AREAS = DEFAULT_TOPIC_AREAS


def topic_areas(path=None):
    """المجالات: من topics.json لو موجود وصالح، وإلا الافتراضية."""
    path = path or TOPICS_FILE
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        return list(DEFAULT_TOPIC_AREAS)
    if not isinstance(data, list):
        return list(DEFAULT_TOPIC_AREAS)
    items = [x.strip() for x in data if isinstance(x, str) and x.strip()]
    return items or list(DEFAULT_TOPIC_AREAS)

FORMATS = [
    'قصة سردية متسلسلة بحبكة وذروة',
    'قائمة: 5 حقائق مذهلة عن الموضوع، كل حقيقة في مشهد أو أكثر',
    'أسئلة وأجوبة: يطرح سؤالا في كل مشهد ثم يجيب عنه',
    'مقارنة بين شيئين أو فترتين أو نظريتين مع تحليل الفروق',
    'لغز: يبدأ بسؤال غامض ثم يكشف الحل تدريجيا',
    'ماذا لو: سيناريو افتراضي مبني على حقائق علمية',
    'أسطورة مقابل حقيقة: يعرض الشائع عن الموضوع ثم يكشف ما ثبت فعلا وما لم يثبت',
    'رحلة زمنية: يتتبع الموضوع عبر محطات زمنية مع شرح كيف تغيّر الفهم',
    'تحقيق وثائقي: يطرح لغزا ثم يستعرض الأدلة المتاحة ويتحفظ على غير المؤكد',
    'خلف الكواليس: ما لا يعرفه الناس عن كيف حدث الشيء ولماذا']


def topic_key(t):
    """مفتاح مقارنة موضوعين: من غير تشكيل ولا اختلافات رسم."""
    t = re.sub(r"[\(\[].*?[\)\]]", " ", str(t))
    t = strip_tashkeel(t)
    t = re.sub(r"[إأآٱ]", "ا", t).replace("ى", "ي").replace("ة", "ه")
    return re.sub(r"\s+", " ", t).strip()


def is_repeat(topic, used):
    """الموضوع ده اتستخدم قبل كده (أو قريب منه)؟"""
    k = topic_key(topic)
    if not k:
        return False
    kw = set(k.split())
    for u in used or []:
        uk = topic_key(u)
        if uk == k:
            return True
        uw = set(uk.split())
        small = min(len(kw), len(uw))
        if small >= 2 and len(kw & uw) / small >= 0.75:
            return True
    return False


def pick_area(state, rng=random, path=None):
    """مجال جديد، مع تجنّب آخر 3 مجالات."""
    areas = topic_areas(path)
    recent = list(state.get("recent_areas", []))[-3:]
    pool = [a for a in areas if a not in recent] or areas
    a = rng.choice(pool)
    state["recent_areas"] = (recent + [a])[-3:]
    return a


def record_attempt(state, topic, keep=60):
    """يسجل الموضوع أول ما يتولد، عشان ما يتكررش حتى لو التشغيل فشل.

    history.json بيتكتب بس بعد نجاح النشر، فمن غيره أي تشغيل فاشل كان
    بيسيب الموضوع مفتوح للتكرار.
    """
    if not isinstance(state, dict):
        return
    t = str(topic or "").strip()
    if not t:
        return
    lst = [str(x) for x in (state.get("attempted_topics") or [])]
    k = topic_key(t)
    if any(topic_key(x) == k for x in lst):
        return
    lst.append(t)
    state["attempted_topics"] = lst[-keep:]


def pick_format(state, rng=random):
    """صيغة سرد مختلفة عن آخر مرة."""
    fmts = [f for f in FORMATS if f != state.get("last_fmt")] or FORMATS
    fmt = rng.choice(fmts)
    state["last_fmt"] = fmt
    return fmt
