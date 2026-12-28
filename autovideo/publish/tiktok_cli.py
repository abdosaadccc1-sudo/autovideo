#!/usr/bin/env python3
"""رفع فيديو كمسودة على TikTok (بيتشاف كعملية منفصلة).

  python -m autovideo.publish.tiktok_cli auth          ربط الحساب (مرة واحدة)
  python autovideo/publish/tiktok_cli.py video.mp4     رفع فيديو

المسار الافتراضي: مسودة في الإنبوكس. النشر المباشر لا يُفتح إلا بعد
موافقة التطبيق صراحةً عبر TIKTOK_APP_APPROVED=1 وبوابة TIKTOK_DIRECT_POST=1.
منقول حرفياً من tiktok_upload.py القديم. ملفات tiktok.json و
tiktok_token.json بتتقري من جذر المشروع زي الأول.
"""
import json, os, secrets, subprocess, sys, time
from urllib.parse import parse_qs, urlencode, urlparse

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
# جذر المشروع: publish -> autovideo -> المشروع (مكان tiktok.json و tiktok_token.json)
ROOT = os.path.dirname(os.path.dirname(HERE))
KEYS = os.path.join(ROOT, "tiktok.json")
TOKEN = os.path.join(ROOT, "tiktok_token.json")
REDIRECT = "https://abdosaadccc1-sudo.github.io/tiktok-app/"
AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
INIT_URL = "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/"
SCOPES = "user.info.basic,user.info.stats,video.list,video.upload"
# النشر المباشر (Content Posting API): مسار تاني جنب الإنبوكس، متقفل افتراضيًا
DIRECT_URL = "https://open.tiktokapis.com/v2/post/publish/video/init/"
CREATOR_URL = "https://open.tiktokapis.com/v2/post/publish/creator_info/query/"
DIRECT_SCOPES = SCOPES + ",video.publish"
MB = 1024 * 1024
# قيود التقسيم من TikTok (Media Transfer Guide، قسم Chunk restrictions):
# - total_chunk_count = video_size // chunk_size (بالتقريب لتحت)
# - كل حتة من 5MB لـ64MB، والأخيرة ممكن تبقى أكبر من chunk_size لحد 128MB
#   عشان تشيل الباقي
# - أصغر من 5MB تترفع كاملة، وأكبر من 64MB لازم تترفع على حتت
# - من حتة واحدة لحد 1000 حتة، وبالترتيب
MIN_CHUNK = 5 * MB
MAX_CHUNK = 64 * MB
MAX_LAST_CHUNK = 128 * MB
MAX_CHUNKS = 1000
WHOLE_LIMIT = 64 * MB
PREFERRED_CHUNK = 10 * MB


def chunk_plan(size):
    """(chunk_size, total_chunk_count) حسب قواعد TikTok بالحرف.

    الحتة الأخيرة بتاخد الباقي كله (ممكن تبقى أكبر من chunk_size)،
    فمفيش حتة أخيرة أصغر من 5MB زي ما كان بيحصل مع التقريب لفوق.
    """
    if size <= 0:
        raise ValueError("حجم غير صالح: %r" % (size,))
    if size <= WHOLE_LIMIT:
        # 64MB أو أقل: حتة واحدة، وchunk_size = حجم الفيديو كله
        return size, 1
    chunk = PREFERRED_CHUNK
    count = size // chunk  # التقريب لتحت زي ما الـdocs بتقول
    if count > MAX_CHUNKS:
        # حجم ضخم: نكبّر الحتة عشان نفضل تحت حد الـ1000 حتة
        chunk = min(MAX_CHUNK, -(-size // MAX_CHUNKS))
        count = size // chunk
    return chunk, max(1, count)


def die(msg):
    sys.exit("❌ " + msg)


def uncertain(msg):
    print("⚠️ نتيجة الرفع غير مؤكدة: " + msg, file=sys.stderr, flush=True)
    raise SystemExit(75)


def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def token_request(data):
    keys = load(KEYS) or die("ملف tiktok.json مش موجود")
    data.update(client_key=keys["client_key"], client_secret=keys["client_secret"])
    r = requests.post(TOKEN_URL, data=data, timeout=30)
    try:
        j = r.json()
    except ValueError:
        die("رد غير مفهوم من TikTok: HTTP %s" % r.status_code)
    if "access_token" not in j:
        die("TikTok رفض: %s - %s" % (j.get("error"), j.get("error_description")))
    j["expires_at"] = time.time() + j.get("expires_in", 0)
    fd = os.open(TOKEN, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(j, f)
    return j


def auth():
    keys = load(KEYS) or die("ملف tiktok.json مش موجود")
    state = secrets.token_hex(16)
    url = AUTH_URL + "?" + urlencode({
        "client_key": keys["client_key"],
        "scope": DIRECT_SCOPES if direct_post() else SCOPES, "response_type": "code",
        "redirect_uri": REDIRECT, "state": state})
    print("\nافتح الرابط ده ووافق:\n\n" + url + "\n")
    try:
        subprocess.run(["termux-open-url", url], timeout=10)
    except (OSError, subprocess.SubprocessError):
        pass
    back = input("بعد الموافقة انسخ رابط الصفحة كله من شريط العنوان والزقه هنا:\n").strip()
    q = parse_qs(urlparse(back).query)
    if "error" in q:
        die("%s %s" % (q["error"][0], q.get("error_description", [""])[0]))
    if "code" not in q:
        die("الرابط مفيهوش code. انسخ الرابط كامل")
    if q.get("state", [""])[0] != state:
        die("الرابط ده من محاولة قديمة. شغّل auth من الأول")
    j = token_request({"grant_type": "authorization_code", "code": q["code"][0],
                       "redirect_uri": REDIRECT})
    if "video.upload" not in j.get("scope", ""):
        die("صلاحية video.upload متوافقش عليها")
    if direct_post() and "video.publish" not in j.get("scope", ""):
        die("صلاحية video.publish متوافقش عليها")
    print("✅ الحساب اتربط")


def access_token():
    t = load(TOKEN) or die("الحساب مش مربوط. شغّل: python tiktok_upload.py auth")
    if time.time() > t.get("expires_at", 0) - 300:
        t = token_request({"grant_type": "refresh_token",
                           "refresh_token": t["refresh_token"]})
    return t["access_token"]


def direct_post():
    """النشر العام يتطلب موافقة التطبيق + تفعيلًا صريحًا منفصلًا."""
    enabled = os.environ.get("TIKTOK_DIRECT_POST", "").strip().lower() in (
        "1", "true", "yes")
    approved = os.environ.get("TIKTOK_APP_APPROVED", "").strip().lower() in (
        "1", "true", "yes")
    return enabled and approved


def caption(desc_file):
    """الوصف اللي بيروح مع البوست المباشر (TikTok بيقبل لحد 2200 حرف)."""
    if not desc_file or not os.path.isfile(desc_file):
        return ""
    try:
        with open(desc_file, encoding="utf-8") as f:
            return f.read().strip()[:2200]
    except OSError:
        return ""


def privacy_level(token):
    """مستوى الخصوصية لازم ييجي من creator_info. قبل مراجعة Content Posting API
    TikTok بيرجع SELF_ONLY بس، فأي بوست مباشر بيطلع خاص."""
    want = os.environ.get("TIKTOK_PRIVACY_LEVEL", "").strip()
    r = requests.post(CREATOR_URL, timeout=30, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json; charset=UTF-8"})
    try:
        j = r.json()
    except ValueError:
        die("رد غير مفهوم من TikTok: HTTP %s" % r.status_code)
    err = j.get("error", {})
    if err.get("code") != "ok":
        die("TikTok رفض طلب بيانات الحساب: %s - %s" %
            (err.get("code"), err.get("message")))
    allowed = ((j.get("data") or {}).get("privacy_level_options") or [])
    if want and want in allowed:
        return want
    if not allowed or "SELF_ONLY" in allowed:
        return "SELF_ONLY"
    return allowed[0]


def upload(path, desc_file=None):
    if not os.path.isfile(path):
        die("الملف مش موجود: " + path)
    size = os.path.getsize(path)
    if not size:
        die("الملف فاضي")
    # لحد 64MB حتة واحدة، وأكبر من كده حتت 10MB والأخيرة بتاخد الباقي
    chunk, count = chunk_plan(size)
    if not 1 <= count <= MAX_CHUNKS:
        die("عدد الحتت %d خارج المسموح (1..%d) لحجم %d بايت" %
            (count, MAX_CHUNKS, size))
    last = size - (count - 1) * chunk
    print("📤 TikTok: الحجم %d بايت، الحتة %d بايت، عدد الحتت %d، الأخيرة %d بايت"
          % (size, chunk, count, last), flush=True)
    token = access_token()
    direct = direct_post()
    body = {"source_info": {"source": "FILE_UPLOAD", "video_size": size,
                            "chunk_size": chunk, "total_chunk_count": count}}
    if direct:
        body["post_info"] = {"title": caption(desc_file),
                             "privacy_level": privacy_level(token),
                             "disable_comment": False, "disable_duet": False,
                             "disable_stitch": False}
    r = requests.post(DIRECT_URL if direct else INIT_URL, timeout=30, headers={
        "Authorization": "Bearer " + token,
        "Content-Type": "application/json; charset=UTF-8"}, json=body)
    try:
        j = r.json()
    except ValueError:
        die("رد غير مفهوم من TikTok: HTTP %s" % r.status_code)
    err = j.get("error", {})
    if err.get("code") != "ok":
        die("TikTok رفض: %s - %s" % (err.get("code"), err.get("message")))
    url = j["data"]["upload_url"]
    ext = os.path.splitext(path)[1].lower()
    mime = {".mov": "video/quicktime", ".webm": "video/webm"}.get(ext, "video/mp4")
    with open(path, "rb") as f:
        for i in range(count):
            start = i * chunk
            data = f.read(chunk if i < count - 1 else size - start)
            try:
                p = requests.put(url, data=data, timeout=600, headers={
                    "Content-Type": mime, "Content-Length": str(len(data)),
                    "Content-Range": "bytes %d-%d/%d" % (start, start + len(data) - 1, size)})
                code = p.status_code
            except requests.RequestException as e:
                uncertain("اتصال الشبكة انقطع أثناء الجزء %d: %s" %
                          (i + 1, type(e).__name__))
            if code in (201, 206):
                pass
            elif code in (408, 425, 429) or code >= 500:
                uncertain("HTTP %s أثناء إرسال الجزء %d" % (code, i + 1))
            else:
                die("الرفع رُفض في الجزء %d: HTTP %s" % (i + 1, code))
            print("اترفع جزء %d من %d" % (i + 1, count))
    publish_id = (j.get("data") or {}).get("publish_id")
    if not publish_id:
        uncertain("الأجزاء اتبعت، لكن TikTok لم يرجع publish_id؛ لا تعاود الرفع تلقائيًا")
    if direct:
        print("✅ الفيديو اتنشر على البروفايل (privacy=%s)" %
              body["post_info"]["privacy_level"])
    else:
        print("✅ الفيديو اتبعت. افتح إشعارات TikTok وكمّل النشر.")
    print("publish_id:", publish_id)
    if desc_file and os.path.isfile(desc_file):
        try:
            import subprocess
            txt = open(desc_file, encoding="utf-8").read().strip()
            subprocess.run(["termux-clipboard-set"], input=txt.encode("utf-8"), timeout=15)
            subprocess.run(["termux-notification", "--title", "TikTok: الوصف اتنسخ",
                            "--content", "افتح المحرر والصق الوصف في خانة إضافة وصف"], timeout=15)
            print("📋 الوصف اتنسخ للحافظة")
        except Exception as e:
            print("تعذر نسخ الوصف:", repr(e)[:100])


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        sys.exit(__doc__)
    if sys.argv[1] == "auth":
        auth()
    else:
        upload(sys.argv[1], sys.argv[2] if len(sys.argv) == 3 else None)
