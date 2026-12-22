"""صفحة الأحداث وتغذية Atom و service worker بتاع اللوحة."""
import hashlib
import html
import json
import os
import re
import time

from autovideo import config

BASE = config.BASE
PORT = 8767

SW_JS = """
self.addEventListener('install', e => self.skipWaiting());
self.addEventListener('activate', e => e.waitUntil(self.clients.claim()));
"""

_TS_RE = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) (RESULT: .*)$")


def collect_events(limit=20, base=None):
    """أحداث (نجاح/فشل/توقف) من سجلات الفيديو + events.jsonl بتاع جدولة القرآن."""
    base = base or BASE
    ev = []
    for name in ("panel.log", "log.txt"):
        p = os.path.join(base, name)
        try:
            with open(p, "rb") as f:
                f.seek(max(0, os.path.getsize(p) - 400000))
                raw = f.read().decode("utf-8", "replace")
        except OSError:
            continue
        for ln in raw.splitlines():
            m = _TS_RE.match(ln.strip())
            if not m:
                continue
            t, txt = m.group(1), m.group(2)
            if "SUCCESS" in txt:
                ev.append((t, "✅ تم إنشاء الفيديو ورفعه", txt[:160]))
            elif "STOPPED" in txt:
                ev.append((t, "⏸ توقف الفيديو مؤقتاً (الحصة خلصت)",
                           "التقدم محفوظ وهيكمل في المحاولة الجاية. " + txt[:120]))
            elif "FAILED" in txt:
                ev.append((t, "❌ فشل إنشاء الفيديو", txt[:160]))
    try:
        with open(os.path.join(base, "events.jsonl"), encoding="utf-8",
                  errors="ignore") as f:
            for ln in f.read().splitlines()[-100:]:
                try:
                    e = json.loads(ln)
                    ev.append((e["ts"], e["text"], ""))
                except Exception:
                    pass
    except OSError:
        pass
    seen, out = set(), []
    for t, title, body in sorted(ev, reverse=True):
        key = (t, title)
        if key not in seen:
            seen.add(key)
            out.append((t, title, body))
    return out[:limit]


def events_html(base=None):
    rows = "".join('<div class="ev"><b>%s</b><br><small>%s</small><br>%s</div>'
                   % (html.escape(title), html.escape(t), html.escape(body))
                   for t, title, body in collect_events(base=base))
    return ('<!doctype html><html lang="ar" dir="rtl"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>إشعارات AutoVideo</title></head>'
            '<body style="font-family:sans-serif;padding:12px"><h3>إشعارات AutoVideo</h3>'
            + (rows or "<p>لا توجد أحداث بعد.</p>") + "</body></html>")


def events_atom(base=None, port=PORT):
    def iso(t):
        try:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                 time.gmtime(time.mktime(time.strptime(t, "%Y-%m-%d %H:%M:%S"))))
        except Exception:
            return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

    evs = collect_events(base=base)
    items = "".join(
        '<entry><title>%s</title><id>urn:autovideo:%s:%s</id><updated>%s</updated>'
        '<link href="http://127.0.0.1:%d/"/><content type="text">%s</content></entry>' % (
            html.escape(title), t.replace(" ", "T"),
            hashlib.md5(title.encode("utf-8")).hexdigest()[:8], iso(t), port,
            html.escape(body or title))
        for t, title, body in evs)
    return ('<?xml version="1.0" encoding="utf-8"?><feed xmlns="http://www.w3.org/2005/Atom">'
            '<title>AutoVideo</title><id>urn:autovideo:feed</id><updated>%s</updated>%s</feed>'
            % (iso(evs[0][0]) if evs else iso(""), items))
