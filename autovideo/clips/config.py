"""إعدادات المقاطع القصيرة: مفاتيح config.json، وقيمها الافتراضية، وتصحيحها.

كل مفتاح هنا بيتقري من config.json بنفس الطريقة (نوع + حدود)، فأي رقم غلط
في الإعدادات مايكسرش البناء: بيتظبط على أقرب قيمة مسموحة ويتقال في اللوج.
"""
from dataclasses import dataclass

# المفاتيح اللي المستخدم بيقدر يكتبها في config.json.
DEFAULTS = {
    "clips_enabled": True,          # تشغيل مرحلة المقاطع بعد الفيديو النهائي
    "clip_count": 4,                # عدد المقاطع المطلوبة (بيتصحح لـ3..5)
    "clip_min_seconds": 15.0,
    "clip_max_seconds": 45.0,
    "clip_target_seconds": 30.0,
    # الخطّاف لازم يخلص في أول كام ثانية. 3 ثواني كانت مستحيلة على الراوي ده:
    # جملة 15 كلمة على ~100 كلمة/دقيقة بتاخد 9 ثواني، فماكانش فيه خطّاف أبدًا.
    "clip_hook_max_seconds": 6.0,
    "clip_min_gap_seconds": 8.0,    # أقل مسافة بين مقطعين عشان مايبقوش نفس الحتة
    "clip_width": 1080,
    "clip_height": 1920,
    "clip_caption_font_size": 60,   # الترجمة المحروقة في الإطار العمودي
    "clip_caption_margin_v": 420,   # المسافة من تحت (بعيد عن واجهة ريلز)
    "clip_caption_alignment": 2,    # 2 = تحت في النص
    "clip_caption_words": 5,        # أقصى كلمات في سطر الترجمة
    "clip_crop_bottom_pct": 0.12,   # بنشيل شريط الترجمة القديم من تحت المصدر
    "clip_crf": 20,
    "clip_preset": "veryfast",
    "clip_watermark": True,
    "ig_max_seconds": 60,           # حد إنستجرام: فوقه المقطع هو اللي يتنشر
    "ig_clips_enabled": False,      # نشر المقطع على إنستجرام: مقفول لحد ما نشوف واحد
}

# 3-5 هو اللي اتطلب؛ أقل من كده مش توزيع، وأكتر من كده إغراق للقناة.
MIN_CLIPS, MAX_CLIPS = 3, 5


@dataclass(frozen=True)
class ClipConfig:
    """قيم المقاطع بعد التصحيح (أرقام بايثون، مش JSON)."""
    count: int
    min_seconds: float
    max_seconds: float
    target_seconds: float
    hook_max_seconds: float
    min_gap_seconds: float
    width: int
    height: int
    caption_font_size: int
    caption_margin_v: int
    caption_alignment: int
    caption_words: int
    crop_bottom_pct: float
    crf: int
    preset: str
    watermark: bool


def _get(cfg, key):
    try:
        return (cfg or {}).get(key, DEFAULTS[key])
    except AttributeError:
        return DEFAULTS[key]


def _num(cfg, key, lo=None, hi=None):
    """رقم من الإعدادات، وإلا الافتراضي، مصحّح على الحدود."""
    default = float(DEFAULTS[key])
    try:
        v = float(_get(cfg, key))
    except (TypeError, ValueError):
        v = default
    if lo is not None and v < lo:
        v = lo
    if hi is not None and v > hi:
        v = hi
    return v


def _int(cfg, key, lo=None, hi=None):
    v = _num(cfg, key, lo, hi)
    return int(round(v))


def _bool(cfg, key):
    v = _get(cfg, key)
    if isinstance(v, bool):
        return v
    if isinstance(v, str):
        return v.strip().lower() in ("1", "true", "yes", "on", "نعم")
    return bool(v)


def from_config(cfg=None):
    """ClipConfig من config.json، بقيم مصحّحة (مافيش استثناء بيطلع من هنا)."""
    mn = _num(cfg, "clip_min_seconds", 5.0, 60.0)
    mx = _num(cfg, "clip_max_seconds", 5.0, 120.0)
    if mx < mn + 1.0:
        mx = mn + 1.0
    target = _num(cfg, "clip_target_seconds", mn, mx)
    return ClipConfig(
        count=_int(cfg, "clip_count", MIN_CLIPS, MAX_CLIPS),
        min_seconds=mn,
        max_seconds=mx,
        target_seconds=target,
        hook_max_seconds=_num(cfg, "clip_hook_max_seconds", 0.5, 8.0),
        min_gap_seconds=_num(cfg, "clip_min_gap_seconds", 0.0, 60.0),
        width=_int(cfg, "clip_width", 240, 2160),
        height=_int(cfg, "clip_height", 240, 3840),
        caption_font_size=_int(cfg, "clip_caption_font_size", 12, 200),
        caption_margin_v=_int(cfg, "clip_caption_margin_v", 0, 1900),
        caption_alignment=_int(cfg, "clip_caption_alignment", 1, 9),
        caption_words=_int(cfg, "clip_caption_words", 1, 12),
        crop_bottom_pct=_num(cfg, "clip_crop_bottom_pct", 0.0, 0.4),
        crf=_int(cfg, "clip_crf", 10, 40),
        preset=str(_get(cfg, "clip_preset") or DEFAULTS["clip_preset"]),
        watermark=_bool(cfg, "clip_watermark"),
    )


def ig_clips_enabled(cfg=None):
    """ننشر مقطع على إنستجرام بدل ما نتخطى الفيديو الطويل؟

    مقفول افتراضيًا عن قصد: المقاطع بتتعمل وتتسجل في job["clips"]، بس أول
    مقطع لازم حد يشوفه قبل ما يطلع على حساب حقيقي. التفعيل بمفتاح واحد.
    """
    return _bool(cfg, "ig_clips_enabled")


def ig_max_seconds(cfg=None):
    """حد طول فيديو إنستجرام بالثواني (60 افتراضيًا).

    الرقم ده هو اللي بيحوّل حد إنستجرام من حيطة لقناة: أي فيديو أطول منه
    بينشر مقطع قصير منه بدل ما يتخطى.
    """
    v = _num(cfg, "ig_max_seconds", 10.0, 900.0)
    return int(v) if abs(v - int(v)) < 1e-9 else v
