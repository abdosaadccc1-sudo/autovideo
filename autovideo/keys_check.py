"""فحص صلاحية مفاتيح وتوكنات المنصات (شبكة فقط، بدون أي نشر)."""
import json
import os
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


def _meta_check(cfg):
    token = cfg.get("fb_page_token") or cfg.get("page_token")
    app_id = cfg.get("fb_app_id")
    app_secret = cfg.get("fb_app_secret")

    item = {
        "id": "instagram",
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

    if not app_id or not app_secret:
        item["state"] = "offline"
        item["msg"] = "معرّف التطبيق أو سره غير موجود"
        return item

    try:
        response = requests.get(
            f"https://graph.facebook.com/{GRAPH_VERSION}/debug_token",
            params={
                "input_token": token,
                "access_token": app_id + "|" + app_secret,
            },
            timeout=20,
        )
        data = response.json()

        if response.status_code != 200 or data.get("error"):
            item["state"] = "bad"
            item["msg"] = "تعذر التحقق من Meta"
            return item

        info = data.get("data") or {}
        if not info.get("is_valid", False):
            item["state"] = "bad"
            item["msg"] = "رمز الوصول غير صالح"
            return item

        token_expiry = _date(info.get("expires_at"))
        data_expiry = _date(info.get("data_access_expires_at"))

        item.update({
            "state": "ok",
            "msg": "رمز الوصول صالح لدى Meta",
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

    except requests.RequestException:
        item["state"] = "offline"
        item["msg"] = "تعذر الاتصال بخوادم Meta"
        return item
    except (ValueError, TypeError):
        item["state"] = "bad"
        item["msg"] = "استجابة Meta غير مفهومة"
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
            item["state"] = "ok"
            item["msg"] = "الاتصال ناجح — Gemini API يعمل"
            item["models_count"] = len(data.get("models", []))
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


def get_keys():
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception:
        return {
            "items": [],
            "checking": False,
            "error": "تعذر قراءة config.json",
        }

    items = [
        _meta_check(cfg),
        _youtube_check(cfg),
        _gemini_check(cfg),
        _pixabay_check(cfg),
        _cloudflare_check(cfg),
    ]

    return {"items": items, "checking": False}


def refresh_now():
    return get_keys()
