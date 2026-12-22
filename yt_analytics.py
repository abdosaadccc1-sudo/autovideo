import json
import os
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(BASE, "config.json")
HIST = os.path.join(BASE, "history.json")

def get_yt_stats():
    try:
        with open(CONFIG, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    except Exception as e:
        return {"error": "تعذر قراءة config.json: " + str(e)}

    try:
        with open(HIST, "r", encoding="utf-8") as f:
            hist = json.load(f)
    except Exception:
        hist = []

    videos = [h for h in hist if h.get("yt") and len(str(h.get("yt"))) == 11]
    if not videos:
        return {"videos": []}

    try:
        tok_req = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": cfg["yt_client_id"], "client_secret": cfg["yt_client_secret"],
            "refresh_token": cfg["yt_refresh_token"], "grant_type": "refresh_token"
        }, timeout=30)
        tok_req.raise_for_status()
        access_token = tok_req.json()["access_token"]
    except Exception as e:
        return {"error": "فشل تجديد توكن يوتيوب: " + str(e)[:80]}

    headers = {"Authorization": "Bearer " + access_token}
    results = []
    
    for i in range(0, len(videos), 50):
        chunk = videos[i:i+50]
        ids = ",".join([str(v["yt"]) for v in chunk])
        try:
            r = requests.get("https://www.googleapis.com/youtube/v3/videos", params={
                "part": "statistics,snippet", "id": ids
            }, headers=headers, timeout=30)
            
            if not r.ok:
                continue
                
            data = r.json()
            for item in data.get("items", []):
                vid = item["id"]
                stats = item.get("statistics", {})
                snip = item.get("snippet", {})
                results.append({
                    "id": vid,
                    "title": snip.get("title", "بدون عنوان"),
                    "views": int(stats.get("viewCount", 0)),
                    "likes": int(stats.get("likeCount", 0)),
                    "comments": int(stats.get("commentCount", 0)),
                    "published": snip.get("publishedAt", "")[:10]
                })
        except Exception:
            pass

    results.sort(key=lambda x: x["views"], reverse=True)
    return {"videos": results}

if __name__ == "__main__":
    res = get_yt_stats()
    if "error" in res:
        print("❌", res["error"])
    else:
        print(f"✅ تم جلب إحصائيات {len(res['videos'])} فيديو.")
        for v in res["videos"][:5]:
            print(f"🎬 {v['title'][:40]} | 👁️ {v['views']} | 👍 {v['likes']}")
