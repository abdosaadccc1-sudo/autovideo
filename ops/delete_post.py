"""أداة إدارة: تمسح فيديو أو بوست من صفحة الفيسبوك بالـid.

بتستخدم FB_PAGE_TOKEN وFB_PAGE_ID من الأسرار، ومابتدخلش حساب حد في متصفح.
التشغيل محتاج تأكيد صريح: CONFIRM=delete.
"""
import json
import os
import sys

import requests

GRAPH = "https://graph.facebook.com/v27.0"


def main():
    video_id = str(os.environ.get("VIDEO_ID") or "").strip()
    confirm = str(os.environ.get("CONFIRM") or "").strip()
    token = str(os.environ.get("FB_PAGE_TOKEN") or "").strip()
    page_id = str(os.environ.get("FB_PAGE_ID") or "").strip()

    if confirm != "delete":
        print("::error::التشغيل محتاج CONFIRM=delete")
        return 2
    if not video_id or not token:
        print("::error::video_id أو FB_PAGE_TOKEN ناقص")
        return 2

    # 1) نتأكد إن الفيديو لسه موجود، ونعرف مين مالكه
    try:
        r = requests.get("%s/%s" % (GRAPH, video_id),
                         params={"fields": "id,created_time,from", "access_token": token},
                         timeout=30)
        info = r.json() if r.content else {}
    except requests.RequestException as e:
        print("::error::الاتصال بفيسبوك فشل: %s" % type(e).__name__)
        return 1
    print("READ %s: HTTP %s %s" % (video_id, r.status_code,
                                   json.dumps(info, ensure_ascii=False)[:300]))
    if r.status_code != 200:
        print("::error::الفيديو مش موجود أو التوكن مش قادر يقراه")
        return 1
    owner = str(((info.get("from") or {}).get("id")) or "")
    if page_id and owner and owner != page_id:
        print("::error::الفيديو مش على صفحتنا (owner=%s)" % owner)
        return 1

    # 2) المسح
    d = requests.delete("%s/%s" % (GRAPH, video_id),
                        params={"access_token": token}, timeout=30)
    body = d.json() if d.content else {}
    print("DELETE %s: HTTP %s %s" % (video_id, d.status_code,
                                     json.dumps(body, ensure_ascii=False)[:300]))

    # 3) نتأكد إنه اختفى فعلًا
    check = requests.get("%s/%s" % (GRAPH, video_id),
                         params={"fields": "id", "access_token": token}, timeout=30)
    gone = check.status_code != 200
    print("VERIFY %s: HTTP %s -> %s" % (video_id, check.status_code,
                                        "gone" if gone else "still there"))
    if gone:
        print("RESULT: deleted")
        return 0
    print("::error::المسح اترفض أو الفيديو لسه موجود")
    return 1


if __name__ == "__main__":
    sys.exit(main())
