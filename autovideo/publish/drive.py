"""نسخة الفيديو النهائي على Google Drive: رابط يتفرج عليه من الموبايل.

بيشتغل بس لما الطلب يقول upload_drive=true (workflow input drive=true).
بيترفع في درايف صاحبه بنفس توكن drive_refresh_token اللي إنستجرام بيستخدمه،
وبيتشارك "أي حد معاه اللينك" (reader) عشان الرابط يفتح من الموبايل من غير
تسجيل دخول، وبيرجّع webViewLink الحقيقي بعد ما يتأكد من المشاركة.
"""
import mimetypes
import os

import requests

OAUTH_URL = "https://oauth2.googleapis.com/token"
UPLOAD_URL = "https://www.googleapis.com/upload/drive/v3/files"
FILES_URL = "https://www.googleapis.com/drive/v3/files"
VIEW_URL = "https://drive.google.com/file/d/%s/view"


class DriveError(RuntimeError):
    """رفع الدرايف ما كمّلش."""


def _access_token(cfg, http=requests):
    token = cfg.get("drive_refresh_token")
    client_id = cfg.get("yt_client_id")
    client_secret = cfg.get("yt_client_secret")
    if not all(isinstance(x, str) and x for x in (token, client_id, client_secret)):
        raise DriveError(
            "Drive OAuth settings are incomplete "
            "(drive_refresh_token, yt_client_id, yt_client_secret)")
    try:
        r = http.post(OAUTH_URL, data={
            "refresh_token": token, "client_id": client_id,
            "client_secret": client_secret, "grant_type": "refresh_token",
        }, timeout=(15, 45))
    except requests.RequestException as e:
        raise DriveError("Drive token refresh request failed") from e
    if r.status_code != 200:
        raise DriveError("Drive token refresh rejected (HTTP %s)" % r.status_code)
    try:
        access = (r.json() or {}).get("access_token")
    except Exception:
        access = None
    if not access:
        raise DriveError("Drive token refresh returned no access token")
    return access


def download(file_id, dest, cfg=None, http=requests, log=print):
    """بينزّل ملف من الدرايف بنفس توكن المشروع (ملف خاص، مش رابط عام)."""
    cfg = cfg or {}
    if not str(file_id or "").strip():
        raise DriveError("no file id")
    access = _access_token(cfg, http)
    # supportsAllDrives: ملفات درايف المشترك (Shared Drives) بترجع 404 من غيرها.
    r = http.get("%s/%s" % (FILES_URL, file_id),
                 params={"alt": "media", "supportsAllDrives": "true"},
                 headers={"Authorization": "Bearer " + access},
                 timeout=(15, 120), stream=True)
    if r.status_code != 200:
        raise DriveError("Drive download failed (HTTP %s)" % r.status_code)
    parent = os.path.dirname(os.path.abspath(dest))
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(dest, "wb") as f:
        for chunk in r.iter_content(1 << 16):
            if chunk:
                f.write(chunk)
    size = os.path.getsize(dest)
    if not size:
        raise DriveError("Drive download produced an empty file")
    log("DRIVE: %s -> %s (%d بايت)" % (file_id, dest, size))
    return dest


def upload_final(path, cfg=None, http=requests, log=print):
    """بيرفع الملف ويرجع رابط المشاهدة. بيقرا الملف من القرص مش في الميموري."""
    cfg = cfg or {}
    if not os.path.isfile(path):
        raise DriveError("no such file: %s" % path)
    access = _access_token(cfg, http)
    headers = {"Authorization": "Bearer " + access}
    size = os.path.getsize(path)
    ctype = mimetypes.guess_type(path)[0] or "video/mp4"
    try:
        with open(path, "rb") as f:
            r = http.post(UPLOAD_URL, params={"uploadType": "media"},
                          headers=dict(headers, **{"Content-Type": ctype}),
                          data=f, timeout=(15, 600))
    except requests.RequestException as e:
        raise DriveError("Drive upload request failed") from e
    if r.status_code not in (200, 201):
        raise DriveError("Drive upload rejected (HTTP %s): %s"
                         % (r.status_code, (r.text or "")[:160]))
    try:
        file_id = (r.json() or {}).get("id")
    except Exception:
        file_id = None
    if not file_id:
        raise DriveError("Drive upload returned no file id")
    name = str(cfg.get("drive_name") or os.path.basename(path))
    try:
        p = http.patch(FILES_URL + "/" + str(file_id),
                       params={"fields": "id,name,webViewLink"},
                       headers=dict(headers, **{"Content-Type": "application/json"}),
                       json={"name": name}, timeout=(15, 60))
        if p.status_code not in (200, 201):
            log("DRIVE: rename rejected (HTTP %s), the file keeps its default name"
                % p.status_code)
    except requests.RequestException:
        log("DRIVE: rename failed, the file keeps its default name")
    log("DRIVE: uploaded %.1f MB as %r (file id %s)" % (size / 1048576.0, name, file_id))
    share_anyone(file_id, cfg, http=http, log=log)
    return web_view_link(file_id, headers, http=http, log=log)


def share_anyone(file_id, cfg=None, http=requests, log=print):
    """بتخلي أي حد معاه اللينك يفتح الملف، وبتتأكد إن المشاركة اتطبقت فعلًا.

    الرفع نفسه نجح، فمشاركة فاشلة مابتوقفش النشر: بتترجع False وبتتسجل.
    """
    cfg = cfg or {}
    access = _access_token(cfg, http)
    headers = {"Authorization": "Bearer " + access}
    url = FILES_URL + "/" + str(file_id) + "/permissions"
    try:
        r = http.post(url, params={"fields": "id,role,type"},
                      headers=dict(headers, **{"Content-Type": "application/json"}),
                      json={"role": "reader", "type": "anyone"}, timeout=(15, 60))
    except requests.RequestException as e:
        log("DRIVE: public share request failed (%s)" % type(e).__name__)
        return False
    if r.status_code not in (200, 201):
        log("DRIVE: public share rejected (HTTP %s): %s"
            % (r.status_code, (r.text or "")[:160]))
        return False
    # التأكيد من قائمة الصلاحيات نفسها، مش من رد الإنشاء بس.
    ok = False
    try:
        g = http.get(url, params={"fields": "permissions(id,role,type)"},
                     headers=headers, timeout=(15, 60))
        for perm in ((g.json() or {}).get("permissions") or []):
            if perm.get("type") == "anyone" and perm.get("role") in (
                    "reader", "commenter", "writer"):
                ok = True
                break
    except Exception as e:
        log("DRIVE: permissions read failed (%s)" % type(e).__name__)
    if ok:
        log("DRIVE: shared with anyone who has the link")
    else:
        log("DRIVE: public share not confirmed by the permissions list")
    return ok


def web_view_link(file_id, headers, http=requests, log=print):
    """webViewLink من درايف، ولو مش راجع بيرجع رابط المشاهدة المعتاد."""
    try:
        g = http.get(FILES_URL + "/" + str(file_id),
                     params={"fields": "id,webViewLink"}, headers=headers,
                     timeout=(15, 60))
        link = (g.json() or {}).get("webViewLink")
        if isinstance(link, str) and link:
            return link
    except Exception as e:
        log("DRIVE: webViewLink read failed (%s)" % type(e).__name__)
    return VIEW_URL % file_id


def find_id(cfg, name, http=requests):
    """id أحدث ملف بالاسم ده، أو None لو مش موجود."""
    access = _access_token(cfg, http)
    try:
        r = http.get(FILES_URL, params={
            "q": "name='%s' and trashed=false" % name.replace("'", ""),
            "fields": "files(id,name,modifiedTime)", "orderBy": "modifiedTime desc",
            "pageSize": "5"}, headers={"Authorization": "Bearer " + access},
            timeout=(15, 60))
    except requests.RequestException as e:
        raise DriveError("Drive search request failed") from e
    if r.status_code != 200:
        raise DriveError("Drive search rejected (HTTP %s)" % r.status_code)
    try:
        files = (r.json() or {}).get("files") or []
    except Exception:
        files = []
    return (files[0] or {}).get("id") if files else None


def download_to(cfg, file_id, dest, http=requests):
    """بينزّل الملف على القرص. بيرمي DriveError لو فشل."""
    access = _access_token(cfg, http)
    try:
        r = http.get(FILES_URL + "/" + str(file_id), params={"alt": "media"},
                     headers={"Authorization": "Bearer " + access},
                     timeout=(15, 120), stream=True)
    except requests.RequestException as e:
        raise DriveError("Drive download request failed") from e
    if r.status_code != 200:
        raise DriveError("Drive download rejected (HTTP %s)" % r.status_code)
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            for chunk in r.iter_content(65536):
                if chunk:
                    f.write(chunk)
    except Exception as e:
        raise DriveError("Drive download write failed") from e
    if not os.path.getsize(dest):
        raise DriveError("Drive download produced an empty file")
    return dest


def store_file(cfg, name, path, http=requests):
    """بيستبدل محتوى الملف اللي بالاسم ده، أو بيعمل ملف جديد لو مش موجود."""
    if not os.path.isfile(path):
        raise DriveError("no such file: %s" % path)
    access = _access_token(cfg, http)
    headers = {"Authorization": "Bearer " + access}
    fid = find_id(cfg, name, http)
    try:
        with open(path, "rb") as f:
            if fid:
                r = http.patch(UPLOAD_URL + "/" + str(fid),
                               params={"uploadType": "media"},
                               headers=dict(headers, **{"Content-Type": "application/json"}),
                               data=f, timeout=(15, 120))
            else:
                r = http.post(UPLOAD_URL, params={"uploadType": "media"},
                              headers=dict(headers, **{"Content-Type": "application/json"}),
                              data=f, timeout=(15, 120))
    except requests.RequestException as e:
        raise DriveError("Drive store request failed") from e
    if r.status_code not in (200, 201):
        raise DriveError("Drive store rejected (HTTP %s)" % r.status_code)
    if not fid:
        try:
            new_id = (r.json() or {}).get("id")
        except Exception:
            new_id = None
        if not new_id:
            raise DriveError("Drive store returned no file id")
        p = http.patch(FILES_URL + "/" + str(new_id),
                       params={"fields": "id,name"},
                       headers=dict(headers, **{"Content-Type": "application/json"}),
                       json={"name": name}, timeout=(15, 60))
        if p.status_code not in (200, 201):
            raise DriveError("Drive rename rejected (HTTP %s)" % p.status_code)
    return True
