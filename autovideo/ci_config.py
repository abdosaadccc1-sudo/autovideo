"""أسرار مفردة فوق config.json: توكن واحد يتغيّر من غير تعديل الـJSON كله.

كل مفتاح ليه سرّ باسمه في GitHub. السرّ الفاضي معناه "سيب اللي في
config.json زي ما هو"، فالأسرار القديمة مابتتمسحش بالغلط. القيم نفسها
مابتتطبعش أبدًا: الأسماء بس.
"""
import json
import os
import sys

from autovideo import config

OVERRIDES = (
    # مفتاح Gemini: خانة لوحده عشان صاحب المشروع ينسخ مفتاح واحد قصير من
    # AI Studio بدل ما يعدّل CONFIG_JSON كله على الموبايل. فاضي = config.json
    # زي ما هو.
    ("GEMINI_API_KEY", "gemini_key"),
    # نفس السر بالاسم اللي اتكتب فعلًا في جيت هاب مرة (من غير شرطات سفلية).
    # الترتيب مهم: الاسم القياسي الأول، وبعده ده، وبعده config.json.
    ("GEMINIAPIKEY", "gemini_key"),
    ("YT_REFRESH_TOKEN", "yt_refresh_token"),
    ("YT_CLIENT_ID", "yt_client_id"),
    ("YT_CLIENT_SECRET", "yt_client_secret"),
    ("FB_PAGE_TOKEN", "fb_page_token"),
    ("FB_PAGE_ID", "fb_page_id"),
 # سر التطبيق: بيتغيّر من لوحة ميتا، وdebug_token (فحص التوكن وتعليقات
 # فيسبوك) بيحتاجه مع معرّف التطبيق. فاضي = اللي في config.json.
 ("FB_APP_SECRET", "fb_app_secret"),
    ("IG_USER_ID", "ig_user_id"),
    ("YT_REDIRECT_URI", "yt_redirect_uri"),
    # توكن درايف: بيتولد من نفس عميل يوتيوب بصلاحية drive.file، ومابيلمسش
    # توكن يوتيوب عشان الرفع ما يقعش لو التوكن الجديد بايظ.
    ("DRIVE_REFRESH_TOKEN", "drive_refresh_token"),
    # توكن التحليلات: من نفس الموافقة، وباسمه اللي الموديول بيقراه
    # (yt_analytics_refresh_token) - مش نفس اسم توكن الرفع.
    ("YT_ANALYTICS_REFRESH_TOKEN", "yt_analytics_refresh_token"),
    # مزوّد النص البديل: من غيره Gemini لوحده زي الأول
    ("OPENROUTER_API_KEY", "openrouter_key"),
 # مفتاح بيكساباي: بيتغيّر من حساب بيكساباي، والبحث عن الكليبات
 # بيقف على المفتاح ده. فاضي = اللي في config.json.
 ("PIXABAY_API_KEY", "pixabay_key"),
    # كلاودفلير: التوكن ورقم الحساب كانوا جوّه CONFIG_JSON بس، وقيمة السرّ
    # مابتتقريش تاني من جيت هاب، فتبديل التوكن كان معناه إعادة كتابة الـJSON
    # كله. السرّين دول بيغطوا cf_token/cf_account لما يتحددوا بس، وفاضيين
    # معناه config.json زي ما هو.
    ("CF_API_TOKEN", "cf_token"),
    ("CF_ACCOUNT_ID", "cf_account"),
    # توكن مخصص لنداءات Workers AI بس (الصور). لو موجود بياخد أولوية على
    # cf_token في cf_image.pool، وتوكن النشر يفضل مكانه. فاضي = زي الأول.
    ("CF_AI_TOKEN", "cf_ai_token"),
)


def merge(cfg, env=None, log=print):
    """(الإعدادات بعد الدمج، أسماء الأسرار اللي اتطبّقت)."""
    env = os.environ if env is None else env
    out = dict(cfg or {})
    applied = []
    seen = set()
    for secret, key in OVERRIDES:
        value = str(env.get(secret) or "").strip()
        if not value:
            continue
        # CONFIG_JSON.cf_account is the account used by the successful
        # Wrangler deployment. Do not silently replace it with a different
        # CF_ACCOUNT_ID secret: that sends Workers AI requests to an account
        # the deployment credentials have not validated.
        if key == "cf_account":
            configured = str(out.get(key) or "").strip()
            if configured and configured != value:
                log("CONFIG OVERRIDES: CF_ACCOUNT_ID differs from "
                    "CONFIG_JSON cf_account; keeping the configured account")
                continue
        # نفس المفتاح ممكن يبقى له أكتر من سرّ (اسم قياسي واسم متداول):
        # الأول في القايمة هو اللي بيكسب، عشان الاسم الصح مايتغطاش بالغلط.
        if key in seen:
            continue
        out[key] = value
        seen.add(key)
        applied.append(secret)
    if applied:
        log("CONFIG OVERRIDES: applied " + ", ".join(applied)
            + " (names only, values are never logged)")
    else:
        log("CONFIG OVERRIDES: none set, using config.json as is")
    return out, applied


def main(argv=None):
    """`python -m autovideo.ci_config`: يدمج الأسرار في config.json في مكانه."""
    path = os.path.join(config.BASE, "config.json")
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
        if not isinstance(cfg, dict):
            cfg = {}
    except Exception as e:
        print("CONFIG OVERRIDES: config.json مقروش (%r) - هبدأ من فاضي" % (e,),
              flush=True)
        cfg = {}
    merged, applied = merge(cfg)
    if not applied:
        return 0
    try:
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(merged, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
    except Exception as e:
        print("CONFIG OVERRIDES: الكتابة فشلت (%r)" % (e,), flush=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
