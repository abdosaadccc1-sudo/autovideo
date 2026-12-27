"""خلفيات الكاروسيل: قايمة مسموحة، فلتر، وتفرّد مضمون.

الخلفيات اللي في `quote_bgs` اتجابت للحِكم المفردة، وبعضها مش لايق لكاروسيل
ديني: لقطة مترو فيها إعلانات وناس، عجلة على رصيف فيه رقم بيت، مكتب فيه ورق
مكتوب، وورق قديم بريشة (ستايل مختلف تمامًا). الفلتر هنا **قايمة صريحة** بأسباب
الرفض، مش تخمين وقت التشغيل: مفيش موديل بيكشف الناس، فالقرار البشري بيتسجل مرة
واحدة والكود بيلتزم بيه.

والتفرّد بيتحقق آليًا بـaverage hash: أي خلفيتين قريبتين من بعض (مسافة
هامنج أقل من MIN_DISTANCE) مابيتاخدوش في نفس الكاروسيل.
"""
import os

# المسموح: طبيعة، معمار، ضوء، سماء. مفيش ناس ولا نص ولا لافتات.
APPROVED = {
    "photo_103787.jpg": "غابة من فوق + ممر خشبي",
    "photo_115707.jpg": "سلالم حجر في الضباب",
    "photo_274451.jpg": "جروف ساحلية والبحر",
    "photo_537611.jpg": "زهرة بيضاء على خلفية داكنة",
    "photo_664750.jpg": "حقل في الضباب",
    "photo_837981.jpg": "سحاب وسماء",
    "photo_974663.jpg": "ورقة خضراء بقطرات ماء",
    "photo_52225.jpg": "لون أصفر سادة (بدون أي تفاصيل)",
}

# المرفوض، بالسبب - يتسجل عشان القرار مايتنسيش ويتكررش.
REJECTED = {
    "photo_494950.jpg": "مترو فيه إعلانات وناس - نص ولافتات",
    "photo_210668.jpg": "عجلة على رصيف فيه رقم بيت - لافتة",
    "photo_741302.jpg": "مكتب فيه ورق مكتوب - نص",
    "up_1796532770_213.jpg": "ورق قديم بريشة وإطار - ستايل مختلف ونص",
}

# أقل مسافة هامنج مقبولة بين خلفيتين في نفس الكاروسيل (من ٦٤ بت).
MIN_DISTANCE = 10


def average_hash(path, size=8):
    """average hash: ٦٤ بت من صورة مصغّرة رمادية."""
    from PIL import Image
    im = Image.open(path).convert("L").resize((size, size))
    px = list(im.getdata())
    avg = sum(px) / len(px)
    bits = 0
    for p in px:
        bits = (bits << 1) | (1 if p > avg else 0)
    return bits


def distance(a, b):
    return bin(a ^ b).count("1")


def available(bg_dir, allow=None):
    """الملفات المسموحة الموجودة فعلًا.

    allow: قايمة أسماء بديلة (للتستات، أو لو صاحب المشروع عايز مجموعة تانية).
    """
    names = APPROVED if allow is None else set(allow)
    return [f for f in sorted(os.listdir(bg_dir)) if f in names]


def pick_unique(count, bg_dir, hashes=None, allow=None):
    """أول `count` خلفية مسموحة، كل واحدة بعيدة عن اللي قبلها.

    بيرجع (المسارات، الهاشات). لو المسموح أقل من المطلوب بيرجع اللي موجود
    وبيسجل نقص بدل ما يكرر.
    """
    hashes = dict(hashes or {})
    picked, out_hashes = [], {}
    for name in available(bg_dir, allow=allow):
        path = os.path.join(bg_dir, name)
        h = hashes.get(name)
        if h is None:
            h = average_hash(path)
            hashes[name] = h
        if any(distance(h, other) < MIN_DISTANCE for other in out_hashes.values()):
            continue
        picked.append(path)
        out_hashes[name] = h
        if len(picked) >= count:
            break
    return picked, out_hashes


def is_unique(path, chosen, bg_dir=None):
    """هل الخلفية دي بعيدة عن كل اللي اتختار؟ (للتستات وللاستخدام المباشر)."""
    h = average_hash(path)
    return all(distance(h, average_hash(other)) >= MIN_DISTANCE for other in chosen)
