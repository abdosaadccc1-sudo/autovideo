"""نسخة الفيديو النهائي على Google Drive: رابط يتفرج عليه من الموبايل.

بيشتغل بس لما الطلب يقول upload_drive=true (workflow input drive=true).
مابيشاركش الملف مع حد: بيترفع في درايف صاحبه بنفس توكن drive_refresh_token
اللي إنستجرام بيستخدمه، والرابط اللي بيطبع هو رابط المشاهدة.
"""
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


def upload_final(path, cfg=None, http=requests, log=print):
    """بيرفع الملف ويرجع رابط المشاهدة. بيقرا الملف من القرص مش في الميموري."""
    cfg = cfg or {}
    if not os.path.isfile(path):
        raise DriveError("no such file: %s" % path)
    access = _access_token(cfg, http)
    headers = {"Authorization": "Bearer " + access}
    size = os.path.getsize(path)
    try:
        with open(path, "rb") as f:
            r = http.post(UPLOAD_URL, params={"uploadType": "media"},
                          headers=dict(headers, **{"Content-Type": "video/mp4"}),
                          data=f, timeout=(30, 1800))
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
    return VIEW_URL % file_id
