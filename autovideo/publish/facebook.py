"""رفع فيسبوك: فيديو بصورة غلاف (وبدونها لو الصفحة رفضتها)، وصورة كبوست.

بيقرا fb_page_id و fb_page_token بالاسم ده بالتحديد، زي النسخة القديمة.
مش بيستخدم الاسم القديم page_token عن قصد: إعداد فيه الاسم القديم بس كان
بيتخطى فيسبوك بصمت، ولو قبلناه هنا فيسبوك هيبدأ ينشر لوحده.
"""
import os

import requests

from autovideo import config
from autovideo.notify import notify_upload_failure
from autovideo.publish.base import clear_uncertain, is_final_client_error, mark_uncertain
from autovideo.publish.desc import build_desc
from autovideo.upload_log import log_upload_error

# مزوّد صورة الغلاف الافتراضي. المسار الرئيسي بيحطه مرة واحدة، وبيفضل None
# لو محدش حطه، وساعتها الرفع بيمشي من غير غلاف زي الأول.
DEFAULT_THUMB_FN = None

# فيسبوك مقفول لحد ما يبقى فيه إعداد خصوصية حقيقي ومُختبر.
# مسار الفيديو على الجراف (POST /{page}/videos) مابياخدش أي إعداد خصوصية:
# أي رفع معناه بوست عام على الصفحة. يوتيوب بياخد privacy=unlisted، وفيسبوك
# مالوش مقابل، فرفع فيسبوك كان هينشر للعامة في نفس التشغيل اللي المفروض
# يكون غير معلن. لحد ما الخصوصية تبقى موجودة ومختبرة، كل مسارات الرفع
# بترجع من غير ما ترفع، وبتقول السبب في سطر واحد.
FACEBOOK_BLOCKED = ("FACEBOOK: skipped - this path has no privacy setting, so an upload "
                    "would publish publicly; Facebook is forced off until a privacy "
                    "control exists and is tested")


# الفرق بين «مقفول بالإعداد» و«حاول وفشل» هو الفرق بين تشغيل أخضر وتشغيل أحمر.
# العلم ده هو المصدر الوحيد: مقفول = تخطي، حاول وفشل = فشل.
FACEBOOK_DISABLED = False

# السطر اللي بيتطبع لما المنصة تتشال من المطلوب لأنها مقفولة.
# بيختفي أول ما العلم يرجع False، وساعتها المنصة ترجع مطلوبة وفشلها يصرخ.
FACEBOOK_SKIP_LINE = ("FACEBOOK: SKIPPED by configuration (no privacy control yet) - "
                      "not a required upload, so it cannot fail the run")


def disabled():
    """True يعني مقفول بالإعداد. مش معناها إن الرفع حاول وفشل."""
    return bool(FACEBOOK_DISABLED)


# كل المسارات بتفتح على فيسبوك: الفيديو الرئيسي والحكم والأذكار والقرآن.
# القرار للمالك (٢٦ ديسمبر ٢٠٢٦: عايز كل المسارات ترفع على فيسبوك)، مش
# للتخمين. المسار الغلط (اسم مش في القايمة) لسه مابينشرش.
FACEBOOK_ENABLED_ROUTES = ("video", "quotes", "adhkar", "quran")


def enabled_for(route):
    """هل المسار ده مسموح له ينشر على فيسبوك؟"""
    return (not FACEBOOK_DISABLED) and (route in FACEBOOK_ENABLED_ROUTES)


def route_skip_line(route):
    return ("FACEBOOK: SKIPPED by configuration - the %s path is not in "
            "FACEBOOK_ENABLED_ROUTES" % route)


def _blocked(log=print):
    """يسجّل سطر المنع ويرجع True. مكان واحد، فمفيش مسار بيفلت."""
    if not disabled():
        return False
    try:
        log(FACEBOOK_BLOCKED, flush=True)
    except TypeError:
        log(FACEBOOK_BLOCKED)
    return True


def upload_facebook(job, video_path, st=None, save_callback=None, build_desc_fn=None,
                    attach_thumb=True, thumb_fn=None, cfg=None, route="video"):
    """رفع فيديو على صفحة فيسبوك.

    attach_thumb=False بيستخدمه مسار الأذكار: مفيش صورة غلاف لسكريبت تاني.
    thumb_fn(job) بترجع مسار صورة الغلاف أو None. مكانش فيه مزوّد غلاف في
    النسخة القديمة، والسلوك هنا نفسه: من غير مزوّد، مفيش غلاف.
    """
    cfg = config.CFG if cfg is None else cfg
    if _blocked():
        return None
    if not enabled_for(route):
        print(route_skip_line(route), flush=True)
        return None
    build_desc_fn = build_desc_fn or build_desc
    if thumb_fn is None:
        thumb_fn = DEFAULT_THUMB_FN
    page_id, page_token, _source = resolve_page_token(cfg)
    if not page_id or not page_token:
        # الاستخراج بيطبع سببه مرة واحدة في resolve_page_token؛ هنا بنوقف
        # نظيف: مفيش نشر بتوكن مستخدم.
        print("تخطي فيسبوك: مفيش Page token صالح - مفيش نشر")
        return None
    url = f"https://graph.facebook.com/v20.0/{page_id}/videos"
    mark_uncertain(job, "fb_upload_uncertain", st, save_callback)
    try:
        _tp = None
        if attach_thumb and thumb_fn is not None:
            try:
                _tp = thumb_fn(job)
            except Exception as e:
                print("FB thumb skipped:", repr(e)[:100])
            if _tp and not (os.path.isfile(_tp) and os.path.getsize(_tp) > 0):
                _tp = None
        response = None
        for _use_thumb in ((True, False) if _tp else (False,)):
            with open(video_path, "rb") as video_file:
                files = {"source": (os.path.basename(video_path), video_file, "video/mp4")}
                if _use_thumb:
                    with open(_tp, "rb") as _tf:
                        files["thumb"] = ("thumb.jpg", _tf.read(), "image/jpeg")
                data = {"title": str(job.get("title", ""))[:250],
                        "description": build_desc_fn(job, "fb"), "access_token": page_token}
                response = requests.post(url, data=data, files=files, timeout=3600)
            if not (_use_thumb and 400 <= response.status_code < 500
                    and response.status_code not in (408, 425, 429)):
                break
            print("Facebook rejected the thumbnail; retrying without it:", response.status_code)
        if 400 <= response.status_code < 500:
            if is_final_client_error(response.status_code):
                clear_uncertain(job, "fb_upload_uncertain", st, save_callback)
            notify_upload_failure("Facebook", job.get("title", ""),
                                  "HTTP %d" % response.status_code)
            try:
                _body = ""
                try:
                    _body = (response.json().get("error") or {}).get("message") or response.text[:400]
                except Exception:
                    _body = response.text[:400]
                log_upload_error("facebook", job, response.status_code, "4xx", _body)
            except Exception:
                pass
            print("Facebook rejection/uncertain response:", response.status_code)
            return None
        if response.status_code >= 500:
            log_upload_error("facebook", job, response.status_code, "5xx", response.text[:400])
            print("Facebook server error:", response.status_code)
            return None
        video_id = response.json().get("id")
        if not video_id:
            log_upload_error("facebook", job, response.status_code, "no_video_id", response.text[:400])
            print("Facebook response missing video ID")
            return None
        job["fb_video_id"] = video_id
        clear_uncertain(job, "fb_upload_uncertain", st, save_callback)
        print("Facebook uploaded:", video_id)
        return video_id
    except Exception as e:
        try:
            _code = getattr(getattr(e, "response", None), "status_code", None)
            _body = ""
            try:
                _body = (e.response.json().get("error") or {}).get("message") or ""
            except Exception:
                pass
            log_upload_error("facebook", job, _code, type(e).__name__, _body or repr(e)[:300])
        except Exception:
            pass
        print("Facebook upload uncertain:", repr(e)[:150])
        return None


GRAPH_DEFAULT_VERSION = "v23.0"

# نص رد جراف لما التوكن يكون توكن مستخدم مش Page token: بوست الصفحة بيه
# بيرجع publish_actions المهجورة (403) أو 190. الحالتين معناهم «التوكن غلط
# للنشر على صفحة»، والعلاج استخراج Page token مش إعادة المحاولة زي ما هو.
TOKEN_ERROR_HINTS = ("publish_actions", "Invalid OAuth", "(#200)",
                     '"code":190', '"code": 190', '"code":200', '"code": 200')


def _graph_version(cfg):
    v = str((cfg or {}).get("fb_api_version") or GRAPH_DEFAULT_VERSION).strip()
    return v if v.startswith("v") else "v" + v


def _resp_ok(r):
    """نجاح الرد: .ok لو موجود، وإلا من status_code.

    جلسات مختلفة (requests، FakeSession في الاختبارات) مش كلها بتحط .ok،
    والاعتماد عليه لوحده كان بيخلي الاستخراج يفشل على جلسة سليمة.
    """
    ok = getattr(r, "ok", None)
    if ok is not None:
        return bool(ok)
    code = getattr(r, "status_code", None)
    return bool(code is not None and code < 400)


def _page_token_from_graph(page_id, token, cfg=None, http=requests, log=print):
    """(token, source) — Page token حقيقي من توكن مستخدم، أو ("", سبب).

    /{page_id}?fields=access_token الأول، وبعده /me/accounts كاحتياطي
    (نفس اللي tools/get_real_long_token.py بيعمله يدوي).
    """
    graph = "https://graph.facebook.com/" + _graph_version(cfg)
    try:
        r = http.get(graph + "/" + str(page_id),
                     params={"fields": "access_token", "access_token": token},
                     timeout=30)
        data = r.json() if _resp_ok(r) else {}
        got = str((data or {}).get("access_token") or "").strip()
        if got:
            return got, "page"
    except Exception as e:  # noqa: BLE001 - الفشل بيتقرر تحت
        log("FB TOKEN: استخراج توكن الصفحة فشل (%r) - هجرب /me/accounts" % (e,))
    try:
        r = http.get(graph + "/me/accounts",
                     params={"access_token": token}, timeout=30)
        data = r.json() if _resp_ok(r) else {}
        for page in (data or {}).get("data") or []:
            if str(page.get("id")) == str(page_id) and page.get("access_token"):
                return str(page["access_token"]), "accounts"
    except Exception as e:  # noqa: BLE001
        log("FB TOKEN: /me/accounts فشل (%r)" % (e,))
    return "", ("التوكن مش Page token ومش قادر أستخرجه: يا إما مش توكن مستخدم، "
                "يا إما المستخدم مش أدمن على الصفحة %s" % page_id)


# ---- نقطة استخراج واحدة للـPage token ----

# مفتاح الكاش (page_id, التوكن الخام). التشغيل الواحد بيستخرج مرة واحدة بس،
# فكل المسارات - فحص التكرار، الفيديو، الصور، الكاروسيل، التعليقات - بتاخد
# نفس الـPage token من غير ما تعيد النداء على الجراف.
_PAGE_TOKEN_CACHE = {}

PAGE_TOKEN_MISSING = ("FB TOKEN: بيانات الصفحة ناقصة (fb_page_id/fb_page_token) - "
                      "مفيش نشر")
PAGE_TOKEN_READY = "FB TOKEN: Page token جاهز (%s) - كل المسارات بتمشي بالتوكن ده"
PAGE_TOKEN_FAILED = ("FB TOKEN: استخراج Page token فشل - %s؛ مفيش نشر نصفي، "
                     "التشغيل بيتوقف هنا")


def reset_page_token_cache():
    """بيفضّي كاش التوكن. للاختبارات بس."""
    _PAGE_TOKEN_CACHE.clear()


def resolve_page_token(cfg=None, http=None, log=None):
    """(page_id, token, source) — استخراج Page token مرة واحدة قبل أي نداء.

    توكن الإعداد ممكن يكون توكن مستخدم. بوست الصفحة بيه بيرجع
    190/subcode 2069032 «Page access token required» أو 403 publish_actions،
    وده بيحصل في أول نداء (فحص التكرار مثلًا) قبل أي محاولة استخراج. عشان
    كده الاستخراج بيتم هنا مرة واحدة قبل أي نداء، وبعده كل المسارات بتستخدم
    الناتج من الكاش.

    source:
      "config"   - التوكن الخام نفسه Page token (مفيش استخراج احتاج).
      "page"     - اتستخرج من /{page_id}?fields=access_token.
      "accounts" - اتستخرج من /me/accounts.
      "missing"  - الإعداد ناقص fb_page_id أو fb_page_token.
      "failed"   - الاستخراج فشل؛ token = "" وعلى المنادي يوقف نظيف.

    القيمة نفسها مش بتتطبع في أي سطر: السجل بيقول المصدر بس.
    """
    cfg = config.CFG if cfg is None else cfg
    http = requests if http is None else http
    log = print if log is None else log
    page_id = str((cfg or {}).get("fb_page_id") or "").strip()
    raw = str((cfg or {}).get("fb_page_token") or "").strip()
    if not page_id or not raw:
        log(PAGE_TOKEN_MISSING)
        return page_id, "", "missing"
    key = (page_id, raw)
    cached = _PAGE_TOKEN_CACHE.get(key)
    if cached is not None:
        return page_id, cached[0], cached[1]
    token, source = _page_token_from_graph(page_id, raw, cfg=cfg, http=http, log=log)
    if not token:
        _PAGE_TOKEN_CACHE[key] = ("", "failed")
        log(PAGE_TOKEN_FAILED % (source or "سبب غير معروف",))
        return page_id, "", "failed"
    _PAGE_TOKEN_CACHE[key] = (token, source or "page")
    log(PAGE_TOKEN_READY % (source or "page",))
    return page_id, token, source or "page"


def _token_error(r):
    """True لو الرد معناه «التوكن مش Page token» مش رفض محتوى."""
    code = getattr(r, "status_code", None)
    if code not in (400, 403):
        return False
    text = str(getattr(r, "text", "") or "")
    return any(hint in text for hint in TOKEN_ERROR_HINTS)


def upload_facebook_photo(job, image_path, st=None, save_callback=None, cfg=None,
                          route="video"):
    """يرفع صورة على فيسبوك كبوست."""
    cfg = config.CFG if cfg is None else cfg
    if _blocked():
        return None
    if not enabled_for(route):
        print(route_skip_line(route), flush=True)
        return None
    page_id, publish_token, _source = resolve_page_token(cfg)
    if not page_id or not publish_token:
        print("تخطي صورة فيسبوك: مفيش Page token صالح - مفيش نشر")
        return None

    url = f"https://graph.facebook.com/{_graph_version(cfg)}/{page_id}/photos"
    r = None
    for attempt in (1,):
        try:
            with open(image_path, "rb") as f:
                files = {"source": (os.path.basename(image_path), f, "image/jpeg")}
                data = {
                    "message": job.get("quote_text", "حكمة اليوم"),
                    "access_token": publish_token
                }
                r = requests.post(url, data=data, files=files, timeout=120)
        except Exception as e:
            log_upload_error("facebook_photo", job, None, type(e).__name__, repr(e)[:300])
            print("❌ Facebook photo upload error:", repr(e)[:100])
            return None
        if r.ok:
            print("✅ Facebook quote photo uploaded:", r.json().get("id"))
            return r.json().get("id")
        # التوكن هنا Page token من resolve_page_token (اتستخرج قبل أول نداء)،
        # فمفيش إعادة محاولة بتوكن تاني: رفض الجراف معناه فشل حقيقي.
        break
    if r is not None and not r.ok:
        log_upload_error("facebook_photo", job, r.status_code, "photo_failed", (r.text or "")[:400])
        print("❌ Facebook photo upload failed:", r.status_code, (r.text or "")[:150])
    return None
