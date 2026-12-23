"""مزوّدو الميديا اللي المسار الرئيسي بيوصلهم لـ media/.

المزودون هنا بس؛ القرار إنهم يتنادوا إمتى في images.py. أي مزود مش
موجود بيسيب مساره مقفول من غير ما يوقف التشغيل.
"""
import os

from autovideo import config
from autovideo.media import cf_image, commons_pick, images, stock_pick


def cf_generate(cfg=None, vw=None, vh=None, ref_path=None):
    """دالة توليد Cloudflare بنفس توقيع images: (prompt, path) -> bool."""
    cfg = config.CFG if cfg is None else cfg
    if vw is None or vh is None:
        vw, vh = images.video_size(cfg)
    if ref_path is None:
        ref_path = os.path.join(config.BASE, "assets", "owl_reference.jpg")

    def _gen(prompt, path):
        try:
            return cf_image.generate(prompt, path, vw, vh, cfg,
                                     ref_path if os.path.isfile(ref_path) else None,
                                     log=print)
        except Exception as e:
            print("Cloudflare image failed:", repr(e)[:80])
            return False
    return _gen


def build(cfg=None, work=None, scenes=None, style=None, ref_path=None, with_stock=None,
          with_commons=None, topic_en="", asset_callback=None, use_stock=True,
          use_commons=True, used_stock=None):
    """dict المزودين اللي بيتوصل لـ images.make_image و build.py.

    with_stock / with_commons: دوال جاهزة (query, out_path) -> bool، وبتحل
    محل الافتراضيين لو اتبعتت.
    """
    cfg = config.CFG if cfg is None else cfg
    work = work or config.WORK
    scenes = scenes or []
    model = cfg.get("gemini_model", "gemini-3.6-flash")
    out = {"cf_image": cf_generate(cfg, ref_path=ref_path)}
    # مرساة الموضوع لكل برومبت صورة: تمنع الانحراف لمنطقة/مناخ تاني
    anchor = ""
    if str(topic_en or "").strip():
        # قاعدة الثلج انتقلت للقواعد الثابتة لكل مشهد (images.prompt_for)،
        # عشان ما يبقاش في استثناء بيسمح بالثلج من غير ما نقصد
        anchor = ("%s. Same region and the same climate and season as the narration"
                  % str(topic_en).strip())
    out["anchor"] = anchor
    # قايمة معرفات المقاطع المستخدمة: عايشة على المهمة في state.json
    out["used_stock"] = used_stock if isinstance(used_stock, list) else []
    out["topic_en"] = str(topic_en or "")
    if with_stock is not None:
        out["stock_video"] = with_stock
    elif use_stock:
        out["stock_video"] = lambda query, path, **kw: stock_pick.pick_video(
            cfg, model, work, topic_en, query, path, log=print,
            asset_callback=asset_callback, **kw)
    if with_commons is not None:
        out["commons_photo"] = with_commons
    elif use_commons:
        out["commons_photo"] = lambda query, path: commons_pick.pick_photo(
            cfg, model, work, topic_en, query, path, log=print,
            asset_callback=asset_callback, used=out["used_stock"])

    def _ai_fallback(i):
        """بديل المشهد اللي فيديو الستوك بتاعه اترفض: لقطات AI."""
        if i >= len(scenes):
            return False
        return images.ai_shots(i, scenes[i], work, cfg, style, out["cf_image"])

    out["ai_shots_fallback"] = _ai_fallback
    out["image"] = None  # صورة الغلاف المولّدة (تتبني مع fact_check/الغلاف)
    return out
