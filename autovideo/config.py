"""مسارات المشروع وقراءة config.json.

state.json و history.json و config.json و work/ بيفضلوا في جذر المشروع
(المجلد اللي فوق مجلد الحزمة) زي ما هما في النسخة القديمة، فالترقية بتبقى
نسخ ملفات من غير ما حاجة تتحرك على الموبايل.
"""
import json
import os

PKG_DIR = os.path.dirname(os.path.abspath(__file__))
BASE = os.path.dirname(PKG_DIR)

CONFIG_FILE = os.path.join(BASE, "config.json")
CUSTOM_FILE = os.path.join(BASE, "custom_settings.json")
WORK = os.path.join(BASE, "work")

# المفاتيح اللي ليها أكتر من اسم عبر تاريخ المشروع.
# كل قراءة ليها لازم تمر من هنا بدل ما كل ملف يكتبها بطريقته.
TOKEN_KEYS = ("fb_page_token", "page_token")
PAGE_ID_KEYS = ("fb_page_id", "page_id")
IG_USER_KEYS = ("ig_user_id",)

DEFAULT_IG_API_VERSION = "v27.0"


def load(path=None):
    """config.json كامل. {} لو الملف مش موجود، واستثناء واضح لو تالف."""
    path = path or CONFIG_FILE
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        try:
            data = json.load(f)
        except ValueError as e:
            raise ValueError("config.json تالف: %s" % e)
    if not isinstance(data, dict):
        raise ValueError("config.json لازم يكون كائن JSON")
    return data


def _read_custom():
    try:
        with open(CUSTOM_FILE, encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# زي النسخة القديمة: بتتقري مرة واحدة عند التحميل. أي تعديل بعد كده
# بيتقرأ بـ refresh() أو custom().
CFG = load()
CUSTOM_CFG = _read_custom()


def refresh():
    """يعيد قراءة config.json و custom_settings.json."""
    global CFG, CUSTOM_CFG
    CFG = load()
    CUSTOM_CFG = _read_custom()
    return CFG


def custom():
    """قراءة حديثة لإعدادات اللوحة (custom_settings.json)."""
    return _read_custom()


def require(cfg=None):
    """يتأكد إن فيه إعدادات قبل بدء مهمة. بيرمي PermanentError لو مفيش."""
    from autovideo.errors import PermanentError
    cfg = CFG if cfg is None else cfg
    if not cfg:
        raise PermanentError("config.json مش موجود أو فاضي: %s" % CONFIG_FILE)
    return cfg


def get(key, default=None):
    return CFG.get(key, default)


def _first(cfg, keys):
    for k in keys:
        v = cfg.get(k)
        if v:
            return v
    return None


def page_token(cfg=None):
    """توكن الصفحة: fb_page_token الأول، وبعده الاسم القديم page_token."""
    return _first(CFG if cfg is None else cfg, TOKEN_KEYS)


def page_id(cfg=None):
    return _first(CFG if cfg is None else cfg, PAGE_ID_KEYS)


GEMINI_KEYS = ("gemini_key", "gemini_api_key", "google_api_key")
PIXABAY_KEYS = ("pixabay_key", "pixabay_api_key")


def gemini_key(cfg=None):
    """مفتاح Gemini، بأي اسم من الأسماء اللي اتكتبت في الإعدادات."""
    return _first(CFG if cfg is None else cfg, GEMINI_KEYS) or ""


def pixabay_key(cfg=None):
    """مفتاح Pixabay، بنفس فكرة المفاتيح اللي ليها أكتر من اسم."""
    return _first(CFG if cfg is None else cfg, PIXABAY_KEYS) or ""


def gemini_model(cfg=None, default="gemini-3.6-flash"):
    return str((CFG if cfg is None else cfg).get("gemini_model") or default).strip() or default


def adhkar_dir(cfg=None):
    """مجلد فيديوهات الأذكار.

    من adhkar_dir في الإعدادات لو موجود، وإلا Downloads/Adhkar على الموبايل
    (Termux)، وإلا <BASE>/adhkar_out. المسار القديم كان ~/storage/downloads
    دايمًا، وده مش موجود على runner فكان بيوقف الأذكار.
    """
    cfg = CFG if cfg is None else (cfg or {})
    try:
        pinned = str((cfg or {}).get("adhkar_dir") or "").strip()
    except AttributeError:
        pinned = ""
    if pinned:
        return os.path.expanduser(pinned)
    legacy = os.path.expanduser("~/storage/downloads/Adhkar")
    if os.path.isdir(os.path.dirname(legacy)):
        return legacy
    return os.path.join(BASE, "adhkar_out")


def ig_user_id(cfg=None):
    return _first(CFG if cfg is None else cfg, IG_USER_KEYS)


def ig_api_version(cfg=None, default=DEFAULT_IG_API_VERSION):
    """إصدار Graph API: من الإعدادات، وإلا الافتراضي، وبادئة v مضمونة."""
    v = str((CFG if cfg is None else cfg).get("ig_api_version") or default).strip()
    return v if v.startswith("v") else "v" + v


def ensure_work():
    os.makedirs(WORK, exist_ok=True)
    return WORK
