"""Smoke: upload_all عبر المنصات الأربعة بمزودات وهمية، من غير أي نت."""
import os, sys, tempfile, types
sys.path.insert(0, "/tmp/avnew")
sys.path.insert(0, "/tmp/avnew/tests")
from helpers import FakeRequests, FakeResponse
from autovideo import upload_log, config, state as st_mod
from autovideo.publish import youtube, facebook, tiktok, instagram, orchestrator

tmp = tempfile.mkdtemp()
video = os.path.join(tmp, "final.mp4")
open(video, "wb").write(b"x" * 5000)
upload_log.UPLOAD_LOG = os.path.join(tmp, "upload_errors.jsonl")

http = FakeRequests()
def yt_post(url, **k):
    if "oauth2" in url:
        return FakeResponse(200, {"access_token": "tok"})
    return FakeResponse(200, {}, {"Location": "https://upload.invalid/s"})
http.post_fn = yt_post
http.put_fn = lambda url, **k: FakeResponse(200, {"id": "yt-1"})
http.get_fn = lambda url, **k: FakeResponse(200, {"offset": 999999, "status_code": "FINISHED"})
youtube.requests = http
facebook.requests = http
youtube.notify_upload_failure = facebook.notify_upload_failure = tiktok.notify_upload_failure = lambda *a, **k: None

# facebook: نفس الـ http بيرد على graph بمعرّف
def fb_post(url, **k):
    if "graph.facebook.com" in url:
        if url.endswith("/media"):
            return FakeResponse(200, {"id": "c1", "uri": "https://upload.invalid/u"})
        if "media_publish" in url:
            return FakeResponse(200, {"id": "ig-1"})
        return FakeResponse(200, {"id": "fb-1"})
    return yt_post(url, **k)
http.post_fn = fb_post

# tiktok: العملية المنفصلة
tiktok.BASE = tmp
tiktok.subprocess = types.SimpleNamespace(run=lambda *a, **k: types.SimpleNamespace(returncode=0))
config.CFG.update({"fb_page_id": "p", "fb_page_token": "T", "ig_user_id": "1789",
                   "yt_client_id": "c", "yt_client_secret": "s", "yt_refresh_token": "r"})
instagram._duration = lambda p: 42.0
instagram._fix = lambda p: p

# إنستجرام: نمرر الـ http الوهمي من بره (المسار الرئيسي بيعمل نفس الشيء
# لما يجي يمرر مزود وهمي في الاختبارات).
def ig_fn(job, path, st=None, save_callback=None):
    return instagram.upload_instagram(job, path, st, save_callback=save_callback, http=http)
orchestrator.FUNCS["instagram"] = ig_fn

job = {"title": "smoke title", "description": "d", "hashtags": ["#a"]}
saved = []
cfg = {"fb_page_id": "p", "fb_page_token": "T", "ig_user_id": "1789",
       "yt_client_id": "c", "yt_client_secret": "s", "yt_refresh_token": "r"}
youtube.upload_youtube.__defaults__  # noqa
res = orchestrator.upload_all(
    ["youtube", "facebook", "tiktok", "instagram"], job, video, {"job": job}, saved.append)
print("results:", res)
print("ids:", {k: job.get(k) for k in ("video_id", "fb_video_id", "tiktok_done", "ig_media_id")})
print("saves:", len(saved), "errors file:", os.path.exists(upload_log.UPLOAD_LOG))
assert res == {"youtube": True, "facebook": True, "tiktok": True, "instagram": True}, res
assert job["video_id"] == "yt-1" and job["fb_video_id"] == "fb-1"
assert job["tiktok_done"] is True and job["ig_media_id"] == "ig-1"
print("SMOKE OK")
