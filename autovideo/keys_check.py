"""فحص صلاحية مفاتيح وتوكنات المنصات (شبكة فقط، بدون أي نشر)."""
import json
import os
import re
import sys
import requests
from datetime import datetime, timezone

from autovideo import config as _config

BASE = _config.BASE
CONFIG = os.path.join(BASE, "config.json")
GRAPH_VERSION = "v27.0"


def _date(value):
    try:
        if not value:
            return None
        return datetime.fromtimestamp(
            int(value), timezone.utc
        ).astimezone().strftime("%Y-%m-%d %H:%M")
    except (TypeError, ValueError, OSError, OverflowError):
        return None


def _graph_error(data, response):
    """تفاصيل خطأ Meta: كود ورسالة فقط، ومن غير أي قيمة سرية.

    الرسالة ممكن تكون فيها التوكن لو Meta حبّت تكرره، فبنخفي أي سلسلة
    طويلة قبل ما تتكتب في اللوج.
    """
    err = (data or {}).get("error") or {}
    bits = ["http=%s" % response.status_code]
    for key in ("code", "error_subcode", "type"):
        if err.get(key) is not None:
            bits.append("%s=%s" % (key, err.get(key)))
    msg = str(err.get("message") or "")
    msg = re.sub(r"[A-Za-z0-9_\-]{20,}", "<hidden>", msg)[:160]
    if msg:
        bits.append(msg)
    return " ".join(bits)


def _token_probe(token, page_id):
    """إيه نوع الرمز ده؟ توكن صفحتنا، ولا توكن مستخدم، ولا ميت؟

    النداء على /me مالوش علاقة بسرّ التطبيق، فبيقول الحقيقة حتى لو السرّ قديم.
    """
    try:
        response = requests.get(
            "https://graph.facebook.com/%s/me" % GRAPH_VERSION,
            params={"fields": "id,name", "access_token": token},
            timeout=20,
        )
        data = response.json()
    except requests.RequestException:
        return "probe: تعذر الاتصال"
    except (ValueError, TypeError):
        return "probe: استجابة غير مفهومة"
    if response.status_code == 200 and data.get("id"):
        kind = "page" if str(data["id"]) == str(page_id) else "not-page"
        return "probe: ok %s id=%s name=%s" % (
            kind, data.get("id"), str(data.get("name") or "")[:40])
    return "probe: " + _graph_error(data, response)


def _app_check(app_id, app_secret):
    """هل سرّ التطبيق الحالي صح؟ نداء بتوكن التطبيق نفسه (app_id|secret).

    مهم عشان debug_token بيرجّع نفس الخطأ لو الرمز اللي بنفحصه مش مفهوم،
    فمن غير الفحص ده مش بنعرف إذا كان السرّ نفسه قديم ولا لأ.
    """
    try:
        response = requests.get(
            "https://graph.facebook.com/%s/%s" % (GRAPH_VERSION, app_id),
            params={"fields": "id,name",
                    "access_token": "%s|%s" % (app_id, app_secret)},
            timeout=20,
        )
        data = response.json()
    except requests.RequestException:
        return "app: تعذر الاتصال"
    except (ValueError, TypeError):
        return "app: استجابة غير مفهومة"
    if response.status_code == 200 and data.get("id"):
        return "app: ok %s" % (str(data.get("name") or "")[:40],)
    return "app: " + _graph_error(data, response)


def _token_shape(token):
    """شكل الرمز من غير ما نطبع قيمته: الطول وأول/آخر حروف وعلامات الفساد."""
    t = str(token or "")
    flags = []
    if any(c.isspace() for c in t):
        flags.append("space")
    if any(c in "\"'`<>" for c in t):
        flags.append("quote")
    if any(ord(c) > 127 for c in t):
        flags.append("nonascii")
    if any(c in "{}[]" for c in t):
        flags.append("brackets")
    return "shape len=%d head=%s tail=%s %s" % (
        len(t), t[:3], t[-3:] if len(t) >= 3 else "", ",".join(flags) or "clean")


def _meta_check(cfg):
    token = cfg.get("fb_page_token") or cfg.get("page_token")
    app_id = cfg.get("fb_app_id")
    app_secret = cfg.get("fb_app_secret")

    item = {
        "id": "instagram",
        "platform": "page_token",
        "name": "Instagram (Page Token)",
        "state": "missing",
        "msg": "بيانات الفحص غير مكتملة",
        "expires": None,
        "expiry_label": "انتهاء الوصول للبيانات",
        "token_expires": None,
        "data_access_expires": None,
    }

    if not token:
        item["msg"] = "رمز الصفحة غير موجود"
        return item

    # الرمز بيفحص نفسه: input_token = access_token = token. ده بيشتغل مع توكن
    # صفحة صالح، وبيغني عن سرّ التطبيق — والسرّ بيتغيّر بالReset فيبطّل، فمش
    # عايزين الفحص يعتمد عليه. لو فشل ولسه فيه سرّ، بنجرب بيه كاحتياطي.
    attempts = [("self", str(token))]
    if app_id and app_secret:
        attempts.append(("app", "%s|%s" % (app_id, app_secret)))

    last_error = ""
    for method, auth in attempts:
        try:
            response = requests.get(
                f"https://graph.facebook.com/{GRAPH_VERSION}/debug_token",
                params={"input_token": token, "access_token": auth},
                timeout=20,
            )
            data = response.json()
        except requests.RequestException:
            item["state"] = "offline"
            item["msg"] = "تعذر الاتصال بخوادم Meta"
            return item
        except (ValueError, TypeError):
            item["state"] = "bad"
            item["msg"] = "استجابة Meta غير مفهومة"
            return item

        if response.status_code == 200 and not data.get("error"):
            info = data.get("data") or {}
            if not info.get("is_valid", False):
                item["state"] = "bad"
                item["msg"] = "رمز الوصول غير صالح"
                return item
            token_expiry = _date(info.get("expires_at"))
            data_expiry = _date(info.get("data_access_expires_at"))
            item.update({
                "state": "ok",
                "msg": "رمز الوصول صالح لدى Meta (فحص %s)" % method,
                "token_expires": token_expiry or "غير محدد",
                "data_access_expires": data_expiry or "غير محدد",
                "expires": data_expiry,
                "token_type": info.get("type", ""),
                "permissions": info.get("scopes") or [],
            })
            if data_expiry:
                item["msg"] += " — انتهاء الوصول للبيانات: " + data_expiry
            elif token_expiry:
                item["msg"] += " — انتهاء الرمز: " + token_expiry
            return item

        last_error = _graph_error(data, response)

    item["state"] = "bad"
    item["msg"] = ("تعذر التحقق من Meta — " + last_error
                   + " / " + _token_shape(token))
    return item


def _youtube_check(cfg):
    item = {
        "id": "youtube",
        "name": "YouTube",
        "state": "missing",
        "msg": "بيانات YouTube غير موجودة",
    }

    client_id = cfg.get("yt_client_id")
    client_secret = cfg.get("yt_client_secret")
    refresh_token = cfg.get("yt_refresh_token")

    if not all((client_id, client_secret, refresh_token)):
        item["msg"] = "بيانات OAuth غير مكتملة"
        return item

    try:
        token_response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": client_id,
                "client_secret": client_secret,
                "refresh_token": refresh_token,
                "grant_type": "refresh_token",
            },
            timeout=30,
        )
        token_data = token_response.json()
        access_token = token_data.get("access_token")

        if token_response.status_code != 200 or not access_token:
            error = token_data.get("error", "")
            item["state"] = (
                "bad" if error in ("invalid_grant", "invalid_client")
                else "offline"
            )
            item["msg"] = (
                "Refresh Token غير صالح"
                if error == "invalid_grant"
                else "فشل تجديد رمز YouTube"
            )
            return item

        channel_response = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "id,snippet", "mine": "true"},
            headers={"Authorization": "Bearer " + access_token},
            timeout=30,
        )
        channel_data = channel_response.json()

        if channel_response.status_code == 200 and channel_data.get("items"):
            channel = channel_data["items"][0]
            channel_name = channel.get("snippet", {}).get(
                "title", "اسم غير متاح"
            )
            item.update({
                "state": "ok",
                "msg": "الاتصال ناجح — القناة: " + channel_name,
                "channel": channel_name,
            })
            return item

        errors = channel_data.get("error", {}).get("errors") or []
        reason = errors[0].get("reason", "") if errors else ""
        item["state"] = "bad"
        item["msg"] = (
            "صلاحيات YouTube غير كافية"
            if reason == "insufficientPermissions"
            else "تعذر الوصول إلى قناة YouTube"
        )
        return item

    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم YouTube"
        return item
    except (ValueError, TypeError, KeyError):
        item["state"] = "bad"
        item["msg"] = "استجابة YouTube غير مفهومة"
        return item


GEMINI_PROBE_PROMPT = "اكتب كلمة: تمام"
GEMINI_PROBE_TOKENS = 8


def _gemini_generate_probe(cfg, key):
    """نداء توليد صغير: المفتاح بيولّد فعلًا ولا لأ؟

    200 = شغال. 429 = المفتاح سليم بس الحصة مشغولة (مش سبب فشل الفحص).
    400/401/403 = مفتاح غلط أو ناقص. أي حاجة تانية = تعذر الاتصال.
    """
    model = str(cfg.get("gemini_model") or "gemini-3.5-flash-lite").strip()
    url = ("https://generativelanguage.googleapis.com/v1beta/models/%s:generateContent"
           % model)
    body = {"contents": [{"parts": [{"text": GEMINI_PROBE_PROMPT}]}],
            "generationConfig": {"maxOutputTokens": GEMINI_PROBE_TOKENS}}
    try:
        r = requests.post(url, headers={"x-goog-api-key": key}, json=body,
                          timeout=40)
    except requests.RequestException:
        return {"state": "offline", "msg": "تعذر الاتصال بخوادم Gemini",
                "model": model}
    code = getattr(r, "status_code", 0)
    if code == 200:
        try:
            cands = (r.json() or {}).get("candidates") or []
        except (ValueError, TypeError):
            cands = []
        if cands:
            return {"state": "ok", "msg": "الاتصال ناجح — المفتاح يولّد رد فعلًا",
                    "model": model}
        return {"state": "offline", "msg": "Gemini رد 200 من غير نص",
                "model": model}
    if code == 429:
        return {"state": "ok", "msg": "المفتاح سليم — الحصة مشغولة دلوقتي (429)",
                "model": model}
    if code in (400, 401, 403):
        return {"state": "bad", "msg": "مفتاح Gemini مرفوض (HTTP %s): %s"
                % (code, str(getattr(r, "text", ""))[:120]), "model": model}
    return {"state": "offline", "msg": "تعذر الاتصال بخدمة Gemini (HTTP %s)" % code,
            "model": model}


def _gemini_check(cfg):
    item = {
        "id": "gemini",
        "name": "Gemini",
        "state": "missing",
        "msg": "مفتاح Gemini غير موجود",
    }

    key = cfg.get("gemini_key")
    if not key:
        return item

    try:
        response = requests.get(
            "https://generativelanguage.googleapis.com/v1beta/models",
            headers={"x-goog-api-key": key},
            params={"pageSize": 5},
            timeout=30,
        )

        if response.status_code == 200:
            data = response.json()
            item["models_count"] = len(data.get("models", []))
            # قائمة الموديلات بتعدّي حتى لما المفتاح يكون ناقص الصلاحية على
            # التوليد، والمفتاح المتنسخ ناقص بيرجع 400 API_KEY_INVALID. فبنولّد
            # فعلاً ٨ توكينز: الفحص يقول المفتاح شغال، مش بس مقبول في القائمة.
            probe = _gemini_generate_probe(cfg, key)
            item["state"] = probe["state"]
            item["msg"] = probe["msg"]
            if probe.get("model"):
                item["model"] = probe["model"]
            return item

        try:
            error = response.json().get("error", {})
            status = error.get("status", "")
        except (ValueError, TypeError):
            status = ""

        item["state"] = (
            "bad" if response.status_code in (400, 401, 403)
            else "offline"
        )
        item["msg"] = (
            "مفتاح Gemini غير صالح أو غير مصرح"
            if response.status_code in (400, 401, 403)
            else "تعذر الاتصال بخدمة Gemini"
        )
        return item

    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Gemini"
        return item
    except (ValueError, TypeError):
        item["state"] = "bad"
        item["msg"] = "استجابة Gemini غير مفهومة"
        return item

def _pixabay_check(cfg):
    item = {
        "id": "pixabay",
        "name": "Pixabay",
        "state": "missing",
        "msg": "مفتاح Pixabay غير موجود",
    }

    key = cfg.get("pixabay_key")
    if not key:
        return item

    try:
        response = requests.get(
            "https://pixabay.com/api/",
            params={
                "key": key,
                "q": "nature",
                "image_type": "photo",
                "per_page": 3,
            },
            timeout=25,
        )

        if response.status_code == 200:
            data = response.json()
            if isinstance(data.get("hits"), list):
                item["state"] = "ok"
                item["msg"] = "الاتصال ناجح — Pixabay API يعمل"
                return item

        item["state"] = (
            "bad" if response.status_code in (400, 401, 403)
            else "offline"
        )
        item["msg"] = (
            "مفتاح Pixabay غير صالح أو غير مصرح"
            if item["state"] == "bad"
            else "تعذر الاتصال بخدمة Pixabay"
        )
        return item

    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Pixabay"
        return item
    except (ValueError, TypeError, KeyError):
        item["state"] = "bad"
        item["msg"] = "استجابة Pixabay غير مفهومة"
        return item


def _cloudflare_check(cfg):
    item = {
        "id": "cloudflare",
        "name": "Cloudflare",
        "state": "missing",
        "msg": "رمز Cloudflare غير موجود",
    }

    token = (cfg.get("cf_token") or "").strip()
    account = (cfg.get("cf_account") or "").strip()

    if not token:
        return item

    if not account:
        item["state"] = "bad"
        item["msg"] = "معرّف حساب Cloudflare غير موجود"
        return item

    try:
        response = requests.get(
            "https://api.cloudflare.com/client/v4/user/tokens/verify",
            headers={"Authorization": "Bearer " + token},
            timeout=25,
        )

        try:
            data = response.json()
        except ValueError:
            item["state"] = "offline"
            item["msg"] = "استجابة Cloudflare غير مفهومة"
            return item

        result = data.get("result") or {}

        if response.status_code == 200 and data.get("success") is True:
            if result.get("status") == "active":
                item["state"] = "ok"
                item["msg"] = "الاتصال ناجح — رمز Cloudflare نشط"
            else:
                item["state"] = "bad"
                item["msg"] = "رمز Cloudflare غير نشط"
            return item

        item["state"] = (
            "bad" if response.status_code in (400, 401, 403)
            else "offline"
        )
        item["msg"] = (
            "رمز Cloudflare غير صالح أو غير مصرح"
            if item["state"] == "bad"
            else "تعذر الاتصال بخدمة Cloudflare"
        )
        return item

    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Cloudflare"
        return item


# مفاتيح كل منصة: أسماء بس، والقيم مابتتطبعش ولا بتترجع من هنا.
# الأسماء البديلة (page_id / page_token) بتتقبل زي ما config.py بيقبلها.
CRED_KEYS = {
    "youtube": ("yt_client_id", "yt_client_secret", "yt_refresh_token"),
    "facebook": ("fb_page_id", "fb_page_token"),
    # إنستجرام بيستخدم توكن الصفحة نفسه، ورفع الريل بيعدي على Drive
    "instagram": ("ig_user_id", "fb_page_token", "drive_refresh_token"),
    "gemini": ("gemini_key",),
    "pixabay": ("pixabay_key",),
    "cloudflare": ("cf_token", "cf_account"),
}

ALIASES = {
    "fb_page_id": ("fb_page_id", "page_id"),
    "fb_page_token": ("fb_page_token", "page_token"),
}

PLATFORMS = ("youtube", "facebook", "instagram", "gemini", "pixabay", "cloudflare")


def _present(cfg, name):
    for key in ALIASES.get(name, (name,)):
        if str(cfg.get(key) or "").strip():
            return True
    return False


def creds_report(cfg):
    """مين من مفاتيح كل منصة موجود: أسماء المفاتيح بس، مش قيمها."""
    out = {}
    for platform, names in CRED_KEYS.items():
        present = [n for n in names if _present(cfg, n)]
        out[platform] = {"present": present,
                         "missing": [n for n in names if n not in present]}
    return out


def _facebook_check(cfg):
    item = {
        "id": "facebook",
        "platform": "facebook",
        "name": "Facebook",
        "state": "missing",
        "msg": "مفاتيح فيسبوك غير موجودة",
    }
    page_id = str(cfg.get("fb_page_id") or cfg.get("page_id") or "").strip()
    token = str(cfg.get("fb_page_token") or cfg.get("page_token") or "").strip()

    if not page_id:
        item["msg"] = "معرّف الصفحة (fb_page_id) غير موجود"
        return item
    if not token:
        item["msg"] = "رمز الصفحة (fb_page_token) غير موجود"
        return item

    try:
        response = requests.get(
            "https://graph.facebook.com/%s/%s" % (GRAPH_VERSION, page_id),
            params={"fields": "id,name", "access_token": token},
            timeout=20,
        )
        data = response.json()
        if response.status_code == 200 and data.get("id"):
            item.update({
                "state": "ok",
                "msg": "الاتصال ناجح — الصفحة: " + str(data.get("name") or data["id"]),
                "page": str(data.get("name") or ""),
            })
            app_id = str(cfg.get("fb_app_id") or "")
            app_secret = str(cfg.get("fb_app_secret") or "")
            if app_id and app_secret:
                item["msg"] += " / " + _app_check(app_id, app_secret)
            return item
        item["state"] = ("bad" if response.status_code in (400, 401, 403, 404)
                         else "offline")
        item["msg"] = (("معرّف الصفحة أو رمزها غير صالح — " + _graph_error(data, response)
                        + " / " + _token_shape(token) + " / " + _token_probe(token, page_id)
                        + " / " + (_app_check(str(cfg.get("fb_app_id") or ""),
                                              str(cfg.get("fb_app_secret") or ""))
                                   if cfg.get("fb_app_id") and cfg.get("fb_app_secret")
                                   else "app: معرّف أو سرّ ناقص"))
                       if item["state"] == "bad" else "تعذر الاتصال بخوادم Meta")
        return item
    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Meta"
        return item
    except (ValueError, TypeError):
        item["state"] = "bad"
        item["msg"] = "استجابة Meta غير مفهومة"
        return item


def _instagram_check(cfg):
    item = {
        "id": "instagram_account",
        "platform": "instagram",
        "name": "Instagram",
        "state": "missing",
        "msg": "بيانات حساب إنستجرام غير موجودة",
    }
    user_id = str(cfg.get("ig_user_id") or "").strip()
    token = str(cfg.get("fb_page_token") or cfg.get("page_token") or "").strip()

    if not user_id:
        item["msg"] = "معرّف حساب إنستجرام (ig_user_id) غير موجود"
        return item
    if not token:
        item["msg"] = "رمز الصفحة (fb_page_token) غير موجود"
        return item

    try:
        response = requests.get(
            "https://graph.facebook.com/%s/%s" % (GRAPH_VERSION, user_id),
            params={"fields": "id,username", "access_token": token},
            timeout=20,
        )
        data = response.json()
        if response.status_code == 200 and data.get("id"):
            item.update({
                "state": "ok",
                "msg": "الاتصال ناجح — الحساب: " + str(data.get("username") or data["id"]),
                "username": str(data.get("username") or ""),
            })
            return item
        item["state"] = ("bad" if response.status_code in (400, 401, 403, 404)
                         else "offline")
        item["msg"] = ("معرّف الحساب أو الرمز غير صالح"
                       if item["state"] == "bad" else "تعذر الاتصال بخوادم Meta")
        return item
    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Meta"
        return item
    except (ValueError, TypeError):
        item["state"] = "bad"
        item["msg"] = "استجابة Meta غير مفهومة"
        return item


CHECK_FUNCS = {
    "youtube": _youtube_check,
    "facebook": _facebook_check,
    "instagram": _instagram_check,
    "gemini": _gemini_check,
    "pixabay": _pixabay_check,
    "cloudflare": _cloudflare_check,
}


# ---------- مزودو الصور: نداء حقيقي واحد لكل مزود ----------
# المفاتيح بتعدّي، والصور بترجع 429/402: الفحص لازم يقول إن الصورة نفسها
# بتتولد ولا لأ، مش بس إن التوكن صالح.
IMAGE_PROBE_PROMPT = "empty desert dunes at dawn, no people"
IMAGE_PROBE_SIZE = 256
IMAGE_TIMEOUT = 90


def _image_state(code):
    """حالة المزود من كود HTTP: 402 و429 ليهم اسم صريح لأنهم اللي بيحصلوا."""
    if code == 200:
        return "ok"
    if code == 402:
        return "402"
    if code == 429:
        return "429"
    if code in (401, 403):
        return "auth"
    return "error"


def _image_item(platform, name, code, ok, size=0, extra=""):
    state = _image_state(code) if not ok else "ok"
    if ok:
        msg = "صورة اتولدت (%d بايت)" % size
    else:
        label = {"402": "الدفع مطلوب", "429": "الحد خلص/الطلب كتير",
                 "auth": "التوكن مرفوض"}.get(state, "خطأ")
        msg = "HTTP %s (%s)%s" % (code if code else "?", label,
                                  (" - " + extra) if extra else "")
    return {"id": platform, "platform": platform, "name": name,
            "state": state, "msg": msg, "http": code}


def _probe_cloudflare_image(cfg, log=print):
    """توكن توكن: هل بيرجع صورة ولا 429؟"""
    items = []
    try:
        from autovideo.media import cf_image
        creds = cf_image.pool(cfg)
        model = cf_image.MODEL
    except Exception as e:
        return [_image_item("cloudflare_image", "Cloudflare image", 0, False,
                            extra="cf_image مش متاح: %s" % repr(e)[:80])]
    if not creds:
        return [_image_item("cloudflare_image", "Cloudflare image", 0, False,
                            extra="مفيش توكن/حساب Cloudflare")]
    for n, (tok, acc) in enumerate(creds, 1):
        url = ("https://api.cloudflare.com/client/v4/accounts/%s/ai/run/%s"
               % (acc, model))
        fields = {"prompt": (None, IMAGE_PROBE_PROMPT),
                  "width": (None, str(IMAGE_PROBE_SIZE)),
                  "height": (None, str(IMAGE_PROBE_SIZE))}
        try:
            r = requests.post(url, headers={"Authorization": "Bearer " + tok},
                              files=fields, timeout=(15, IMAGE_TIMEOUT))
        except requests.RequestException as e:
            items.append(_image_item("cloudflare_image_%d" % n,
                                     "Cloudflare image (token %d)" % n, 0, False,
                                     extra=type(e).__name__))
            continue
        if r.ok:
            try:
                from autovideo.media.cf_image import _decode
                img = _decode(r)
            except Exception:
                img = None
            items.append(_image_item("cloudflare_image_%d" % n,
                                     "Cloudflare image (token %d)" % n, 200,
                                     bool(img), size=len(img or b"")))
        else:
            items.append(_image_item("cloudflare_image_%d" % n,
                                     "Cloudflare image (token %d)" % n,
                                     r.status_code, False,
                                     extra=str(r.text or "")[:80].replace("\n", " ")))
    return items


def _probe_pollinations(cfg, log=print):
    import urllib.parse
    url = ("https://image.pollinations.ai/prompt/%s?width=%d&height=%d&nologo=true&seed=1"
           % (urllib.parse.quote(IMAGE_PROBE_PROMPT), IMAGE_PROBE_SIZE,
              IMAGE_PROBE_SIZE))
    try:
        r = requests.get(url, timeout=IMAGE_TIMEOUT)
    except requests.RequestException as e:
        return [_image_item("pollinations", "Pollinations", 0, False,
                            extra=type(e).__name__)]
    ctype = str((getattr(r, "headers", {}) or {}).get("content-type") or "")
    ok = bool(r.ok and ctype.startswith("image/") and len(r.content) > 1000)
    return [_image_item("pollinations", "Pollinations", r.status_code, ok,
                        size=len(getattr(r, "content", b"") or b""))]


def image_report(cfg=None):
    """{"items": [...]} لكل مزود صورة، من غير أي قيمة سرية."""
    if cfg is None:
        try:
            cfg = _read_config()
        except Exception:
            return {"items": [], "error": "تعذر قراءة config.json"}
    items = _probe_cloudflare_image(cfg) + _probe_pollinations(cfg)
    return {"items": items}


def render_images(result):
    lines = []
    for item in result.get("items") or []:
        lines.append("KEY CHECK %s: live %s - %s"
                     % (item.get("platform") or "?", item.get("state") or "?",
                        item.get("msg") or ""))
    if result.get("error"):
        lines.append("KEY CHECK images: " + str(result["error"]))
    return lines


def images_markdown(result):
    rows = ["| image provider | live | detail |", "|---|---|---|"]
    for item in result.get("items") or []:
        rows.append("| %s | %s | %s |"
                    % (item.get("platform") or "?", item.get("state") or "?",
                       item.get("msg") or ""))
    return "\n".join(["### Image providers", ""] + rows) + "\n"


def _read_config():
    with open(CONFIG, "r", encoding="utf-8") as f:
        cfg = json.load(f)
    return cfg if isinstance(cfg, dict) else {}


def get_keys(cfg=None, checks=None):
    """{"items": [...], "creds": {...}}: حالة كل منصة زي ما اللوحة بتعرضها."""
    if cfg is None:
        try:
            cfg = _read_config()
        except Exception:
            return {
                "items": [],
                "creds": {},
                "checking": False,
                "error": "تعذر قراءة config.json",
            }
    cfg = cfg if isinstance(cfg, dict) else {}
    funcs = dict(CHECK_FUNCS)
    funcs.update(checks or {})

    items = [_meta_check(cfg)]
    for platform in PLATFORMS:
        fn = funcs.get(platform)
        if fn is not None:
            item = fn(cfg)
            # الفحوصات القديمة معرّفة بالـid بس؛ السطر الموحّد محتاج اسم المنصة
            if isinstance(item, dict):
                item.setdefault("platform", platform)
            items.append(item)
    return {"items": items, "creds": creds_report(cfg), "checking": False}


def refresh_now():
    return get_keys()


def _platform_state(result, platform):
    for item in result.get("items") or []:
        if str(item.get("platform") or item.get("id") or "") == platform:
            return str(item.get("state") or "?")
    return "unchecked"


def _platform_item(result, platform):
    for item in result.get("items") or []:
        if str(item.get("platform") or "") == platform:
            return item
    return None


def _days_left(epoch, now=None):
    """أيام فاضلة لتاريخ epoch، أو None لو مفيش تاريخ."""
    try:
        e = float(epoch)
    except (TypeError, ValueError):
        return None
    if e <= 0:
        return None
    base = now if now is not None else datetime.now(timezone.utc).timestamp()
    return (e - base) / 86400.0


def expiry_lines(result, now=None, warn_days=14):
    """سطر لكل منصة: أيام فاضلة لتوكنها، أو ليه مفيش تاريخ.

    الفحص ده بيقول قبل ما التوكن يموت، مش بعد ما تشغيل يفشل بسببه. يوتيوب
    ودرايف refresh token مالهمش تاريخ انتهاء ثابت (بيبطّلوا بالإلغاء أو بتغيير
    كلمة السر)، فالسطر بيقول كده والفحص الحيّ هو الإشارة.
    """
    out = []
    tok = _platform_item(result, "page_token") or {}
    for label, key in (("facebook", "token_expires"),
                       ("instagram", "data_access_expires")):
        days = _days_left(tok.get(key), now)
        if days is None:
            out.append("KEY CHECK EXPIRY %s: no expiry reported (never-expiring or "
                       "unknown)" % label)
            continue
        stamp = tok.get(key if key == "token_expires" else key)
        note = "renew soon" if days < warn_days else "ok"
        out.append("KEY CHECK EXPIRY %s: expires at %s (%.1f days left) - %s"
                   % (label, _date(stamp) or stamp, days, note))
    for label in ("youtube", "drive"):
        out.append("KEY CHECK EXPIRY %s: refresh token has no fixed expiry - the live "
                   "check above is the signal" % label)
    return out


def render(result):
    """سطر لكل منصة: المفاتيح اللي موجودة والناقصة، ونتيجة النداء الحقيقي.

    مابيعرضش أي قيمة سرية: أسماء المفاتيح بس.
    """
    creds = result.get("creds") or {}
    lines = []
    for platform in PLATFORMS:
        item = _platform_item(result, platform) or {}
        c = creds.get(platform) or {}
        present = c.get("present") or []
        missing = c.get("missing") or []
        bits = ["creds %d/%d present" % (len(present), len(present) + len(missing))]
        if missing:
            bits.append("missing " + ", ".join(missing))
        bits.append("live " + str(item.get("state") or "unchecked"))
        lines.append("KEY CHECK %s: %s - %s"
                     % (platform, ", ".join(bits), str(item.get("msg") or "")))
    token = _platform_item(result, "page_token")
    if token:
        lines.append("KEY CHECK page_token: live %s - %s"
                     % (token.get("state") or "?", token.get("msg") or ""))
        # أسماء الصلاحيات بس: النداء بيرجّعها في debug_token، والسطر ده هو
        # اللي بيقول هل pages_manage_posts موجود ولا لأ من غير أي رفع.
        perms = token.get("permissions") or []
        if perms:
            lines.append("KEY CHECK page_token permissions: "
                         + ", ".join(sorted(str(p) for p in perms)))
        else:
            lines.append("KEY CHECK page_token permissions: none reported by debug_token")
    lines.append("KEY CHECK SUMMARY: " + ", ".join(
        "%s=%s" % (p, _platform_state(result, p)) for p in PLATFORMS))
    return lines


def summary_markdown(result):
    """ملخص Markdown لصفحة التشغيل (GITHUB_STEP_SUMMARY)."""
    creds = result.get("creds") or {}
    rows = ["| platform | credentials | live | detail |", "|---|---|---|---|"]
    for platform in PLATFORMS:
        c = creds.get(platform) or {}
        present = c.get("present") or []
        missing = c.get("missing") or []
        creds_cell = "%d/%d" % (len(present), len(present) + len(missing))
        if missing:
            creds_cell += " (missing " + ", ".join(missing) + ")"
        detail = ""
        for item in result.get("items") or []:
            if str(item.get("platform") or item.get("id") or "") == platform:
                detail = str(item.get("msg") or "")
                break
        rows.append("| %s | %s | %s | %s |"
                    % (platform, creds_cell, _platform_state(result, platform), detail))
    verdict = ", ".join(
        "%s: %s" % (p, "yes" if _platform_state(result, p) == "ok" else "no")
        for p in PLATFORMS)
    return "\n".join(["### Can this repo publish?", "", verdict, ""] + rows) + "\n"


def main(argv=None):
    """الفحص من الطرفية أو من CI: `python -m autovideo.keys_check`.

    بيطبع سطر لكل منصة، ومابيطبعش أي قيمة سرية، ومابينشرش أي حاجة.
    """
    argv = list(sys.argv[1:] if argv is None else argv)
    summary_path = ""
    if "--summary" in argv:
        i = argv.index("--summary")
        if i + 1 < len(argv):
            summary_path = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    no_images = "--no-images" in argv
    argv = [a for a in argv if a != "--no-images"]
    if argv and argv[0] in ("-h", "--help"):
        print("usage: python -m autovideo.keys_check [--summary PATH] [--no-images]")
        return 0

    result = get_keys()
    if result.get("error"):
        print("KEY CHECK: " + str(result["error"]), flush=True)
        return 2
    for line in render(result):
        print(line, flush=True)
    # الصلاحية: أيام فاضلة قبل ما توكن يموت في نص تشغيل
    expiry = expiry_lines(result)
    for line in expiry:
        print(line, flush=True)

    # الصور: التوكن ممكن يعدّي والنداء يرجع 429/402، وده اللي بيوقف الفيديو
    images = {"items": []} if no_images else image_report()
    image_lines = render_images(images)
    for line in image_lines:
        print(line, flush=True)

    if summary_path:
        try:
            with open(summary_path, "a", encoding="utf-8") as f:
                f.write(summary_markdown(result))
                f.write("\n".join(expiry) + "\n")
                if image_lines:
                    f.write("\n" + images_markdown(images))
        except OSError as e:
            print("KEY CHECK: could not write summary: %s" % (e,), flush=True)

    # الفحص لازم يقول الحقيقة في كود الخروج كمان: قبل كده كان بيطبع "bad"
    # ويرجع 0، فالـworkflow يعدّي أخضر ومفتاح ميت ومحدش واخد باله.
    bad = [p for p in PLATFORMS if _platform_state(result, p) == "bad"]
    if bad:
        print("::error::KEY CHECK: مفتاح أو توكن مرفوض: " + ", ".join(bad),
              flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
