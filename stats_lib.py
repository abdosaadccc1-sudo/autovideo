# stats_lib.py - إحصائيات المنصات الأربع + تحذيرات + إصلاح تلقائي آمن
import os, sys, json, time, datetime, threading
from concurrent.futures import ThreadPoolExecutor
import requests as R

BASE = os.path.dirname(os.path.abspath(__file__))
CACHE = os.path.join(BASE, "stats_cache.json"); SCFG = os.path.join(BASE, "stats_cfg.json")
LOGF = os.path.join(BASE, "smart.log"); LOCK = threading.RLock(); STOP = threading.Event()
TTL = 600

def rj(p, d):
    try: return json.load(open(p, encoding="utf-8"))
    except Exception: return d
def wj(p, o):
    tmp = p + ".tmp"; json.dump(o, open(tmp, "w", encoding="utf-8"), ensure_ascii=False, indent=1); os.replace(tmp, p)
def log(m):
    try: open(LOGF, "a", encoding="utf-8").write("%s [stats] %s\n" % (datetime.datetime.now().strftime("%m-%d %H:%M:%S"), m))
    except Exception: pass
def cfg():
    try:
        sys.path.insert(0, BASE); from auto_video_candidate import CFG; c = dict(CFG)
    except Exception: c = {}
    for k, v in rj(os.path.join(BASE, "config.json"), {}).items(): c.setdefault(k, v)
    return c
def scfg():
    d = {"auto_fix": False, "interval_min": 30}; d.update(rj(SCFG, {})); return d
def iso(t):
    try: return datetime.datetime.fromisoformat(str(t).replace("Z", "+00:00").replace("+0000", "+00:00")).astimezone()
    except Exception: return None
def hours_ago(t):
    d = iso(t); return None if d is None else (datetime.datetime.now().astimezone() - d).total_seconds() / 3600
def gj(url, **kw):
    kw.setdefault("timeout", (12, 25)); r = None
    for _ in range(2):
        try: r = R.get(url, **kw); break
        except Exception as e: err = e; time.sleep(2)
    if r is None: return 0, {"error": {"message": "تعذر الاتصال بالإنترنت (انتهت المهلة) — تأكد من الشبكة ثم اضغط تحديث", "code": 0}}
    try: j = r.json()
    except Exception: j = {}
    return r.status_code, j
def errmsg(j):
    e = j.get("error") if isinstance(j, dict) else None
    return ("%s (code %s)" % (e.get("message", ""), e.get("code", ""))) if isinstance(e, dict) else str(e or j)[:150]

def post(**k):
    d = {"id": "", "title": "", "t": None, "views": None, "likes": 0, "comments": 0, "shares": 0, "url": "", "status": ""}; d.update(k); return d

# ---------------- إنستجرام ----------------
def ig(c):
    uid, tok = c.get("ig_user_id"), c.get("page_token") or c.get("fb_page_token")
    if not uid or not tok: return {"ok": False, "error": "بيانات إنستجرام غير موجودة"}
    ver = str(c.get("ig_api_version") or "v21.0"); ver = ver if ver.startswith("v") else "v" + ver
    g = "https://graph.facebook.com/" + ver
    s, j = gj("%s/%s" % (g, uid), params={"fields": "username,followers_count,media_count", "access_token": tok})
    if s != 200: return {"ok": False, "error": errmsg(j), "auth": (j.get("error") or {}).get("code") in (190, 102, 10, 200)}
    out = {"ok": True, "name": j.get("username"), "followers": j.get("followers_count"), "posts": []}
    s, m = gj("%s/%s/media" % (g, uid), params={"fields": "id,caption,media_type,media_product_type,timestamp,like_count,comments_count,permalink", "limit": 15, "access_token": tok})
    for x in (m.get("data") or []):
        p = post(id=x["id"], title=(x.get("caption") or "")[:70], t=x.get("timestamp"), likes=x.get("like_count") or 0, comments=x.get("comments_count") or 0,
                 url=x.get("permalink", ""), status=(x.get("media_product_type") or x.get("media_type") or ""))
        for mets in ("views,reach,shares,saved", "reach,shares,saved"):
            si, ji = gj("%s/%s/insights" % (g, x["id"]), params={"metric": mets, "access_token": tok})
            if si == 200 and ji.get("data"):
                v = {d["name"]: (d.get("values") or [{}])[0].get("value", 0) for d in ji["data"]}
                p["views"] = v.get("views", v.get("reach")); p["shares"] = v.get("shares", 0); break
        out["posts"].append(p)
    s, q = gj("%s/%s/content_publishing_limit" % (g, uid), params={"fields": "quota_usage,config", "access_token": tok})
    if s == 200 and q.get("data"): out["quota"] = q["data"][0].get("quota_usage")
    return out

# ---------------- فيسبوك ----------------
def fb(c):
    pid = c.get("fb_page_id") or c.get("page_id"); tok = c.get("fb_page_token") or c.get("page_token")
    if not pid or not tok: return {"ok": False, "error": "بيانات صفحة فيسبوك غير موجودة"}
    g = "https://graph.facebook.com/v21.0"
    s, j = gj("%s/%s" % (g, pid), params={"fields": "name,fan_count,followers_count", "access_token": tok})
    if s != 200: return {"ok": False, "error": errmsg(j), "auth": (j.get("error") or {}).get("code") in (190, 102, 10, 200)}
    out = {"ok": True, "name": j.get("name"), "followers": j.get("followers_count") or j.get("fan_count"), "posts": []}
    s, m = gj("%s/%s/published_posts" % (g, pid), params={"fields": "id,message,created_time,permalink_url,shares,reactions.summary(true).limit(0),comments.summary(true).limit(0)", "limit": 15, "access_token": tok})
    for x in (m.get("data") or []):
        p = post(id=x["id"], title=(x.get("message") or "")[:70], t=x.get("created_time"), url=x.get("permalink_url", ""),
                 likes=((x.get("reactions") or {}).get("summary") or {}).get("total_count", 0),
                 comments=((x.get("comments") or {}).get("summary") or {}).get("total_count", 0), shares=(x.get("shares") or {}).get("count", 0))
        for met in ("post_media_view", "post_impressions"):
            si, ji = gj("%s/%s/insights" % (g, x["id"]), params={"metric": met, "access_token": tok})
            if si == 200 and ji.get("data"):
                p["views"] = (ji["data"][0].get("values") or [{}])[0].get("value"); break
        out["posts"].append(p)
    s, v = gj("%s/%s/videos" % (g, pid), params={"fields": "id,description,created_time,permalink_url,views", "limit": 10, "access_token": tok})
    seen = {p["id"].split("_")[-1] for p in out["posts"]}
    for x in (v.get("data") or []):
        if x["id"] in seen: continue
        out["posts"].append(post(id=x["id"], title=(x.get("description") or "")[:70], t=x.get("created_time"), views=x.get("views"), url="https://facebook.com" + x.get("permalink_url", ""), status="video"))
    out["posts"].sort(key=lambda p: p["t"] or "", reverse=True); out["posts"] = out["posts"][:20]
    return out

# ---------------- يوتيوب ----------------
def yt_headers():
    sys.path.insert(0, BASE); from auto_video_candidate import _yt_headers; return _yt_headers()
def yt(c):
    try: h = yt_headers()
    except BaseException as e:
        net = any(x in repr(e) for x in ("Connect", "Timeout", "Max retries", "Connection"))
        return {"ok": False, "error": "تعذر الاتصال بالإنترنت (انتهت المهلة) — تأكد من الشبكة ثم اضغط تحديث" if net else "تعذر تسجيل دخول يوتيوب: " + repr(e)[:90], "auth": not net}
    A = "https://www.googleapis.com/youtube/v3/"
    s, j = gj(A + "channels", params={"part": "statistics,contentDetails,snippet", "mine": "true"}, headers=h)
    if s != 200 or not j.get("items"): return {"ok": False, "error": errmsg(j), "auth": s in (401, 403)}
    ch = j["items"][0]; st = ch["statistics"]
    out = {"ok": True, "name": ch["snippet"]["title"], "followers": int(st.get("subscriberCount", 0)), "total_views": int(st.get("viewCount", 0)), "posts": []}
    up = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    s, pl = gj(A + "playlistItems", params={"part": "contentDetails", "playlistId": up, "maxResults": 15}, headers=h)
    ids = [i["contentDetails"]["videoId"] for i in (pl.get("items") or [])]
    if ids:
        s, v = gj(A + "videos", params={"part": "snippet,statistics,status", "id": ",".join(ids)}, headers=h)
        for x in (v.get("items") or []):
            sn, sx, ss = x["snippet"], x.get("statistics", {}), x.get("status", {})
            out["posts"].append(post(id=x["id"], title=sn["title"][:70], t=sn["publishedAt"], views=int(sx.get("viewCount", 0)), likes=int(sx.get("likeCount", 0)),
                                     comments=int(sx.get("commentCount", 0)), url="https://youtu.be/" + x["id"], status=ss.get("privacyStatus", "") + "|" + ss.get("uploadStatus", "")))
    return out

def yt_set_public(vid):
    h = yt_headers(); h = dict(h); h["Content-Type"] = "application/json"
    r = R.put("https://www.googleapis.com/youtube/v3/videos", params={"part": "status"}, headers=h, timeout=30,
              data=json.dumps({"id": vid, "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False}}))
    return r.status_code == 200, r.text[:120]

# ---------------- تيك توك ----------------
def tt(c):
    try:
        sys.path.insert(0, BASE); import tiktok_upload as T; tok = T.access_token()
    except BaseException as e: return {"ok": False, "error": "الحساب غير مربوط أو التوكن منتهي", "auth": True}
    h = {"Authorization": "Bearer " + tok}; out = {"ok": True, "name": "TikTok", "followers": None, "posts": []}
    s, j = gj("https://open.tiktokapis.com/v2/user/info/", params={"fields": "display_name,follower_count,likes_count,video_count"}, headers=h)
    if s == 200 and (j.get("data") or {}).get("user"): u = j["data"]["user"]; out["name"] = u.get("display_name"); out["followers"] = u.get("follower_count")
    try: r = R.post("https://open.tiktokapis.com/v2/video/list/", params={"fields": "id,title,create_time,view_count,like_count,comment_count,share_count,share_url"}, headers=h, json={"max_count": 20}, timeout=25)
    except Exception: return {"ok": False, "error": "تعذر الاتصال بالإنترنت (انتهت المهلة) — تأكد من الشبكة ثم اضغط تحديث"}
    try: j = r.json()
    except Exception: j = {}
    if r.status_code != 200: return {"ok": False, "error": "صلاحية قراءة الفيديوهات (video.list) غير مفعّلة: " + str((j.get("error") or {}).get("message", ""))[:100], "auth": r.status_code == 401}
    for x in ((j.get("data") or {}).get("videos") or []):
        out["posts"].append(post(id=x["id"], title=(x.get("title") or "")[:70], t=datetime.datetime.fromtimestamp(x.get("create_time", 0)).astimezone().isoformat(),
                                 views=x.get("view_count"), likes=x.get("like_count", 0), comments=x.get("comment_count", 0), shares=x.get("share_count", 0), url=x.get("share_url", "")))
    return out

# ---------------- التحليل والتحذيرات ----------------
NAMES = {"ig": "إنستجرام", "fb": "فيسبوك", "yt": "يوتيوب", "tt": "تيك توك"}
def analyze(data):
    W = []; add = lambda lv, p, m, fix=None: W.append({"level": lv, "p": p, "msg": m, "fix": fix})
    for k, d in data.items():
        n = NAMES[k]
        if not d.get("ok"):
            add("bad", k, "%s: %s" % (n, d.get("error", "خطأ")), None); continue
        ps = d["posts"]; ages = [hours_ago(p["t"]) for p in ps if hours_ago(p["t"]) is not None]
        if ps and ages and min(ages) > 30: add("warn", k, "%s: لم يُنشر شيء منذ %d ساعة" % (n, min(ages)))
        if not ps: add("warn", k, "%s: لا توجد منشورات ظاهرة" % n)
        old = [p for p in ps[:6] if (hours_ago(p["t"]) or 0) > 24 and p["views"] is not None]
        if len(old) >= 3 and sum(1 for p in old if not p["views"]) >= 3: add("bad", k, "%s: %d من آخر %d منشورات بدون أي مشاهدة — الوصول متوقف أو مقيّد" % (n, sum(1 for p in old if not p["views"]), len(old)))
        v = [p["views"] or 0 for p in ps if p["views"] is not None]
        if len(v) >= 8 and sum(v[:4]) < 0.4 * sum(v[4:8]) and sum(v[4:8]) > 20: add("warn", k, "%s: انخفاض ملحوظ في المشاهدات مقارنة بالمنشورات السابقة" % n)
        if k == "ig" and (d.get("quota") or 0) >= 80: add("warn", k, "%s: اقتربت من حد النشر اليومي (%s/100)" % (n, d["quota"]))
        if k == "yt":
            for p in ps:
                priv, _, up = p["status"].partition("|")
                if priv in ("private", "unlisted") and (cfg().get("privacy") or "public") == "public": add("bad", k, "يوتيوب: «%s» ظاهر %s وليس عامًا" % (p["title"][:30], "خاص" if priv == "private" else "غير مدرج"), {"act": "yt_public", "id": p["id"]})
                if up in ("failed", "rejected", "deleted"): add("bad", k, "يوتيوب: «%s» حالة الرفع %s" % (p["title"][:30], up))
    st = rj(os.path.join(BASE, "smart_state.json"), {})
    fl = [s for s in st.get("slots", []) if s.get("status") == "failed"]
    if fl: add("warn", "smart", "الجدولة: فشل %d منشور اليوم (%s)" % (len(fl), "، ".join(s["key"] for s in fl)), {"act": "retry_failed"})
    ms = [s for s in st.get("slots", []) if s.get("status") == "missed"]
    if len(ms) >= 3: add("warn", "smart", "الجدولة: فات موعد %d منشورات اليوم — تأكد أن المنسّق مفعّل واللوحة شغالة" % len(ms))
    return W

def best_hours(data):
    b = {}
    for d in data.values():
        if not d.get("ok"): continue
        vs = [p["views"] for p in d["posts"] if p["views"] is not None]; avg = (sum(vs) / len(vs)) if vs else 0
        for p in d["posts"]:
            t = iso(p["t"])
            if t is None or p["views"] is None: continue
            b.setdefault(t.hour, []).append(p["views"] / avg if avg else 0)
    r = sorted(((sum(v) / len(v), h, len(v)) for h, v in b.items() if len(v) >= 2), reverse=True)[:3]
    return [{"hour": h, "score": round(s, 2), "n": n} for s, h, n in r]

def fix(act, **k):
    if act == "yt_public":
        ok, m = yt_set_public(k["id"]); log("إصلاح: جعل فيديو يوتيوب %s عامًا → %s %s" % (k["id"], ok, m if not ok else "")); return ok, m
    if act == "retry_failed":
        f = os.path.join(BASE, "smart_state.json"); st = rj(f, {}); n = 0
        for s in st.get("slots", []):
            if s.get("status") == "failed" and not s.get("retried"): s["status"] = "pending"; s["retried"] = True; s["t"] = (datetime.datetime.now() - datetime.timedelta(minutes=1)).strftime("%H:%M"); n += 1
        wj(f, st); log("إصلاح: إعادة محاولة %d منشور فاشل" % n); return True, "%d" % n
    return False, "unknown"

def collect(force=False):
    with LOCK:
        c = rj(CACHE, {})
        if not force and c and time.time() - c.get("ts", 0) < TTL: return c
        cf = cfg()
        with ThreadPoolExecutor(4) as ex:
            fs = {k: ex.submit(f, cf) for k, f in (("ig", ig), ("fb", fb), ("yt", yt), ("tt", tt))}
            data = {}
            for k, f in fs.items():
                try: data[k] = f.result(timeout=120)
                except BaseException as e: data[k] = {"ok": False, "error": repr(e)[:120]}
        for d in data.values():
            for p in d.get("posts", []): pass
        out = {"ts": time.time(), "data": data, "warnings": analyze(data), "best": best_hours(data)}
        wj(CACHE, out); return out

def auto_fix_round():
    out = collect(True); n = 0
    for w in out["warnings"]:
        if w.get("fix"):
            try: fix(w["fix"]["act"], **{k: v for k, v in w["fix"].items() if k != "act"}); n += 1
            except Exception as e: log("فشل إصلاح: " + repr(e)[:100])
    if n: collect(True)
    return n

def loop():
    STOP.wait(25)
    try: collect(True)
    except Exception as e: log('خطأ أولي: ' + repr(e)[:100])
    while not STOP.wait(max(5, scfg()["interval_min"]) * 60):
        try:
            if scfg()["auto_fix"]: auto_fix_round()
            else: collect(True)
        except Exception as e: log("خطأ: " + repr(e)[:100])
_T = {"t": None}
def start():
    if _T["t"] and _T["t"].is_alive(): return
    _T["t"] = threading.Thread(target=loop, daemon=True, name="stats"); _T["t"].start()

PAGE = r"""<!doctype html><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1"><title>الإحصائيات</title>
<style>body{font-family:sans-serif;background:#0b0f22;color:#fff;max-width:560px;margin:auto;padding:12px}
.c{background:#182040;border-radius:14px;padding:10px;margin:10px 0}.w{padding:8px;border-radius:10px;margin:5px 0;font-size:14px}
.bad{background:#5a1f26}.warn{background:#5a4a1f}.ok{background:#1f4a2c}button{border:0;border-radius:10px;padding:8px 12px;color:#fff;background:#3a6bff;margin:2px;font-size:15px}
table{width:100%;font-size:12px;border-collapse:collapse}td{padding:3px;border-bottom:1px solid #2a3a66}a{color:#7fd8ff}</style>
<h2>📊 الإحصائيات</h2><div id=b></div><div id=w></div><div id=p></div><div id=h></div>
<script>
var N={ig:'إنستجرام',fb:'فيسبوك',yt:'يوتيوب',tt:'تيك توك'},I={ig:'📸',fb:'👍',yt:'▶️',tt:'🎵'};
function f(n){return n==null?'—':Number(n).toLocaleString('ar-EG')}
function load(force){document.getElementById('b').innerHTML='⏳ جاري الجلب...';
 fetch('/api/st/state'+(force?'?force=1':'')).then(r=>r.json()).then(function(d){
 document.getElementById('b').innerHTML='<button onclick="load(1)">🔄 تحديث الآن</button><button onclick="fixall()">🛠 تنفيذ الإصلاحات</button><button onclick="location.href=\'/\'">⬅ الرئيسية</button><br><label><input type=checkbox '+(d.cfg.auto_fix?'checked':'')+' onchange="fetch(\'/api/st/cfg\',{method:\'POST\',body:JSON.stringify({auto_fix:this.checked})})"> إصلاح تلقائي كل '+d.cfg.interval_min+' دقيقة</label><small> — آخر تحديث: '+new Date(d.ts*1000).toLocaleTimeString('ar-EG')+'</small>';
 document.getElementById('w').innerHTML='<h3>⚠ تحذيرات</h3>'+(d.warnings.length?d.warnings.map(function(w){return '<div class="w '+w.level+'">'+(w.level=='bad'?'❌ ':'⚠ ')+w.msg+(w.fix?' <button onclick=\'fixone('+JSON.stringify(w.fix)+')\'>إصلاح</button>':'')+'</div>'}).join(''):'<div class="w ok">✅ لا توجد مشاكل</div>');
 document.getElementById('p').innerHTML=Object.keys(N).map(function(k){var x=d.data[k]||{};if(!x.ok)return '<div class=c><b>'+I[k]+' '+N[k]+'</b><div class="w bad">'+(x.error||'')+'</div></div>';
  var v=0,l=0,c=0;x.posts.forEach(function(p){v+=p.views||0;l+=p.likes||0;c+=p.comments||0});
  return '<div class=c><b>'+I[k]+' '+N[k]+' — '+(x.name||'')+'</b><br>المتابعون: <b>'+f(x.followers)+'</b> | مشاهدات آخر '+x.posts.length+' منشور: <b>'+f(v)+'</b> | إعجابات: '+f(l)+' | تعليقات: '+f(c)+
  '<table>'+x.posts.slice(0,6).map(function(p){return '<tr><td><a href="'+p.url+'" target=_blank>'+(p.title||'(بدون نص)')+'</a></td><td>👁 '+f(p.views)+'</td><td>❤ '+f(p.likes)+'</td></tr>'}).join('')+'</table></div>'}).join('');
 document.getElementById('h').innerHTML='<div class=c><b>🕒 أفضل ساعات النشر (من نتائجك الفعلية)</b><br>'+(d.best.length?d.best.map(function(b){return b.hour+':00 (×'+b.score+')'}).join(' ، '):'بيانات غير كافية بعد')+'</div>'})}
function fixone(x){fetch('/api/st/fix',{method:'POST',body:JSON.stringify(x)}).then(r=>r.json()).then(function(){load(1)})}
function fixall(){fetch('/api/st/fixall',{method:'POST',body:'{}'}).then(r=>r.json()).then(function(d){alert('تم تنفيذ '+d.n+' إصلاح');load(1)})}
load();
</script>"""

def handle(h, method):
    p = h.path.split("?")[0]
    try:
        if p == "/stats": return h.send_bytes(PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if p == "/api/st/state":
            o = collect("force=1" in h.path); o = dict(o); o["cfg"] = scfg(); return h.send_json(o)
        if p == "/api/st/badge":
            c = rj(CACHE, {}); return h.send_json({"n": len(c.get("warnings", []))})
        d = h.read_body() or {}
        if p == "/api/st/cfg":
            u = rj(SCFG, {}); u.update({k: d[k] for k in ("auto_fix", "interval_min") if k in d}); wj(SCFG, u); return h.send_json({"ok": True})
        if p == "/api/st/fix":
            ok, m = fix(d.get("act"), **{k: v for k, v in d.items() if k != "act"}); return h.send_json({"ok": ok, "msg": m})
        if p == "/api/st/fixall": return h.send_json({"ok": True, "n": auto_fix_round()})
        return h.send_json({"error": "unknown"}, 404)
    except Exception as e:
        return h.send_json({"error": repr(e)[:150]}, 500)
