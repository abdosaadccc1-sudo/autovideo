"""بصمة صورة كل مشهد: تمنع نفس الصورة (أو نفس اللقطة) مرتين في نفس الفيديو.

السبب: مزود الصور لما يقع أو يحصر الطلبات، الكود القديم كان بينسخ صورة المشهد
اللي قبله بالبايت، فالفيديو بيطلع فيه نفس الصورة خمس مرات (تشغيل 144). البصمة
هنا بتتقارن مع كل صورة مقبولة في نفس مجلد العمل:

  * نفس الملف بالبايت (sha1) = تكرار، مرفوض دايمًا.
  * بصمة إدراكية (aHash 8×8 = 64 بت) قريبة = نفس اللقطة بفرق بسيط، مرفوضة
    كصورة جديدة.

الوحدات: ``check`` بتقول لو الصورة تكرار، و``register`` بتسجّل المقبول.
كل مجلد عمل (work) عنده سجله، فبناءين في نفس الوقت مايتلخبطوش، والاختبارات
اللي بتستخدم مجلد مؤقت مالهاش علاقة ببعضها.
"""
import hashlib
import os
import threading

# مسافة هامنج (من 64) اللي تحتها الصورتين بيتشافوا نفس اللقطة.
DEFAULT_NEAR = 10
# مسافة أصغر أوي: نفس الصورة تقريبًا (قص بسيط أو إعادة ترميز JPEG).
DEFAULT_SAME = 2

_lock = threading.Lock()
_seen = {}          # مجلد العمل -> {"sha": {sha: i}, "hash": {i: bits}, "lock": Lock}


def _bucket(work):
    key = os.path.abspath(str(work or "."))
    with _lock:
        b = _seen.get(key)
        if b is None:
            b = {"sha": {}, "hash": {}, "lock": threading.Lock()}
            _seen[key] = b
        return b


def reset(work=None):
    """يفضّي السجل لمجلد عمل واحد، أو كله لو work فاضي (للاختبارات)."""
    with _lock:
        if work is None:
            _seen.clear()
        else:
            _seen.pop(os.path.abspath(str(work)), None)


def limits(cfg=None):
    """(حد «نفس الصورة»، حد «نفس اللقطة») من الإعدادات، في حدود 0-64."""
    cfg = cfg or {}
    try:
        same = int(cfg.get("image_duplicate_same", DEFAULT_SAME))
    except (TypeError, ValueError):
        same = DEFAULT_SAME
    try:
        near = int(cfg.get("image_duplicate_near", DEFAULT_NEAR))
    except (TypeError, ValueError):
        near = DEFAULT_NEAR
    return max(0, min(64, same)), max(0, min(64, near))


def enabled(cfg=None):
    """الفحص شغال؟ (image_duplicate_check=false بيقفله)."""
    raw = (cfg or {}).get("image_duplicate_check", True)
    return str(raw).strip().lower() not in ("0", "false", "no", "off")


def ahash(path):
    """بصمة إدراكية 64 بت: الصورة بتتصغّر 8×8 وكل بكسل يتقارن بالمتوسط."""
    try:
        from PIL import Image
        with Image.open(path) as im:
            small = im.convert("L").resize((8, 8), Image.LANCZOS)
            px = list(small.tobytes())
    except Exception:
        return None
    if not px:
        return None
    avg = sum(px) / float(len(px))
    bits = 0
    for k, p in enumerate(px):
        if p > avg:
            bits |= 1 << k
    return bits


def fingerprint(path):
    """(sha1, بصمة إدراكية) للصورة، أو None لو الملف مش صورة."""
    try:
        with open(path, "rb") as f:
            sha = hashlib.sha1(f.read()).hexdigest()
    except OSError:
        return None
    bits = ahash(path)
    if bits is None:
        return None
    return sha, bits


def distance(a, b):
    """عدد البتات المختلفة بين بصمتين."""
    return bin((int(a) ^ int(b)) & ((1 << 64) - 1)).count("1")


def check(i, path, work, cfg=None):
    """سبب رفض الصورة كتكرار لصورة مشهد تاني، أو None لو جديدة.

    مش بيتسجل حاجة هنا: التسجيل في ``register`` بعد ما الصورة تتحط في مكانها.
    """
    if not enabled(cfg):
        return None
    fp = fingerprint(path)
    if fp is None:
        return None
    sha, bits = fp
    same, near = limits(cfg)
    b = _bucket(work)
    with b["lock"]:
        owner = b["sha"].get(sha)
        if owner is not None and owner != i:
            return "identical to scene %d (same file)" % (owner + 1)
        for j, other in sorted(b["hash"].items()):
            if j == i:
                continue
            d = distance(bits, other)
            if d <= same:
                return "the same picture as scene %d (fingerprint distance %d)" % (j + 1, d)
            if d <= near:
                return "nearly the same shot as scene %d (fingerprint distance %d)" % (j + 1, d)
    return None


def register(i, path, work):
    """تسجيل صورة مقبولة للمشهد i. False لو الملف مش صورة."""
    fp = fingerprint(path)
    if fp is None:
        return False
    sha, bits = fp
    b = _bucket(work)
    with b["lock"]:
        b["sha"].setdefault(sha, i)
        b["hash"][i] = bits
    return True


def accepted(work):
    """عدد الصور المسجّلة في البناء ده."""
    b = _bucket(work)
    with b["lock"]:
        return len(b["hash"])


def pairs(work, cfg=None):
    """كل الأزواج المتشابهة في السجل: [(مشهد، مشهد، مسافة، نفس الصورة؟)]."""
    b = _bucket(work)
    with b["lock"]:
        items = sorted(b["hash"].items())
        shas = {}
        for sha, i in b["sha"].items():
            shas.setdefault(i, sha)
    same, near = limits(cfg)
    out = []
    for a in range(len(items)):
        i, hi = items[a]
        for c in range(a + 1, len(items)):
            j, hj = items[c]
            if shas.get(i) and shas.get(i) == shas.get(j):
                out.append((i, j, 0, True))
                continue
            d = distance(hi, hj)
            if d <= near:
                out.append((i, j, d, d <= same))
    return out
