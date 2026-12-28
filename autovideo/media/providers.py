"""مزوّدو الميديا اللي المسار الرئيسي بيوصلهم لـ media/.

المزودون هنا بس؛ ترتيبهم قابل للضبط محليًا. أي مزود غير مفعّل يفضل مغلقًا.
"""
import os

from autovideo import config
from autovideo.media import depiction
from autovideo.media import ai_horde, cf_image, commons_pick, images, stock_pick


def cf_generate(cfg=None, vw=None, vh=None, ref_path=None):
    """مولّد موحّد يوجّه الطلب بين Horde وCloudflare حسب الإعداد الصريح."""
    cfg = config.CFG if cfg is None else cfg
    if vw is None or vh is None:
        vw, vh = images.video_size(cfg)
    if ref_path is None:
        ref_path = os.path.join(config.BASE, "assets", "owl_reference.jpg")
    horde_enabled = cfg.get("ai_horde_enabled") is True
    order = str(cfg.get("image_provider_order") or "cloudflare_first").strip().lower()
    if order not in ("cloudflare_first", "horde_first"):
        order = "cloudflare_first"
    horde_submission_uncertain = False

    def _horde(prompt, path):
        nonlocal horde_submission_uncertain
        if not horde_enabled or horde_submission_uncertain:
            return False
        try:
            ok = ai_horde.generate(prompt, path, vw, vh, cfg, log=print)
            if ok:
                print("Image provider: AI Horde (generated at low resolution, upscaled locally)")
            return bool(ok)
        except ai_horde.AIHordeUncertain as e:
            # ai_shots may invoke the callback more than once. Never submit another
            # Horde job for this build after an accepted/ambiguous submission.
            horde_submission_uncertain = True
            print("AI Horde outcome uncertain; further Horde submissions blocked for this build:", str(e)[:120])
            return False
        except Exception as e:
            print("AI Horde image failed:", repr(e)[:100])
            return False

    def _cloudflare(prompt, path):
        try:
            ok = cf_image.generate(prompt, path, vw, vh, cfg,
                                   ref_path if os.path.isfile(ref_path) else None,
                                   log=print)
            if ok:
                print("Image provider: Cloudflare")
            return bool(ok)
        except Exception as e:
            print("Cloudflare image failed:", repr(e)[:100])
            return False

    def _gen(prompt, path):
        if horde_enabled and order == "horde_first":
            return _horde(prompt, path) or _cloudflare(prompt, path)
        if _cloudflare(prompt, path):
            return True
        return _horde(prompt, path)

    return _gen


def build(cfg=None, work=None, scenes=None, style=None, ref_path=None, with_stock=None,
          with_commons=None, topic_en="", asset_callback=None, use_stock=True,
          use_commons=True, used_stock=None, topic=""):
    """dict المزودين اللي بيتوصل لـ images.make_image و build.py."""
    cfg = config.CFG if cfg is None else cfg
    work = work or config.WORK
    scenes = scenes or []
    model = cfg.get("gemini_model", "gemini-3.6-flash")
    out = {"cf_image": cf_generate(cfg, ref_path=ref_path),
           "asset_callback": asset_callback}
    anchor = depiction.safe_anchor(topic, topic_en, scenes, cfg)
    out["anchor"] = anchor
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
        if i >= len(scenes):
            return False
        return images.ai_shots(i, scenes[i], work, cfg, style, out["cf_image"])

    out["ai_shots_fallback"] = _ai_fallback
    out["image"] = None
    return out
