"""كاروسيل إنستجرام: الاستنى على حالة الحاوية قبل media_publish.

الخطأ اللي الاختبارات دي بتقفله (Issue #95، تشغيلين 52374374563 و52441546360):
`media_publish` كان بيتنادى على حاوية الكاروسيل الأب قبل ما تخلص معالجة،
فيرجع 9007/subcode 2207027 «الوسائط غير جاهزة للنشر». حاويات الصور كانت
بتتستنى، لكن الأب نفسه لأ.

مفيش أي نداء شبكة هنا: Graph مزيف بالكامل، و`sleep` متسجل مش بينام.
"""
import unittest

from autovideo.carousel import publish as carousel_publish


class Resp:
    def __init__(self, status_code=200, body=None):
        self.status_code = status_code
        self._body = {} if body is None else body
        self.ok = status_code < 400
        self.text = str(self._body)

    def json(self):
        return self._body


NOT_READY = {"error": {"code": 9007, "type": "OAuthException",
                       "message": "Media ID is not available",
                       "error_subcode": 2207027,
                       "error_user_msg": "الوسائط غير جاهزة للنشر، يرجى الانتظار للحظة"}}


class FakeGraph:
    """Graph مزيف لمسار كاروسيل إنستجرام.

    - item_statuses: حالة كل صورة في كل قراءة (آخر قيمة بتتكرر).
    - carousel_statuses: حالة حاوية الكاروسيل الأب في كل قراءة.
    - publish_responses: ردود media_publish بالترتيب (آخر قيمة بتتكرر).
    """

    def __init__(self, item_statuses=None, carousel_statuses=None,
                 publish_responses=None, ig_user_id="IGUSER"):
        self.item_statuses = list(item_statuses or ["FINISHED"])
        self.carousel_statuses = list(carousel_statuses or ["FINISHED"])
        self.publish_responses = list(publish_responses or [Resp(200, {"id": "MEDIA1"})])
        self.ig_user_id = ig_user_id
        self.calls = []          # [("item"|"carousel"|"publish"|"permalink", id)]
        self.items = 0
        self.carousels = 0
        self.publishes = 0
        self._item_seen = {}
        self._carousel_seen = 0

    # ---------- Graph ----------

    def post(self, url, data=None, files=None, headers=None, timeout=None):
        data = data or {}
        if url.endswith("/" + self.ig_user_id + "/media"):
            if str(data.get("is_carousel_item") or "").lower() == "true":
                self.items += 1
                cid = "ITEM%d" % self.items
                self.calls.append(("item", cid))
                return Resp(200, {"id": cid})
            self.carousels += 1
            cid = "CAR%d" % self.carousels
            self.calls.append(("carousel", cid))
            return Resp(200, {"id": cid})
        if url.endswith("/media_publish"):
            self.publishes += 1
            self.calls.append(("publish", data.get("creation_id")))
            idx = min(self.publishes - 1, len(self.publish_responses) - 1)
            return self.publish_responses[idx]
        raise AssertionError("نداء مش متوقع: %s" % url)

    def get(self, url, params=None, timeout=None):
        cid = url.rstrip("/").rsplit("/", 1)[-1]
        if (params or {}).get("fields") == "permalink":
            return Resp(200, {"permalink": "https://www.instagram.com/p/XYZ/"})
        if cid.startswith("ITEM"):
            n = self._item_seen.get(cid, 0)
            self._item_seen[cid] = n + 1
            self.calls.append(("item_status", cid))
            status = self.item_statuses[min(n, len(self.item_statuses) - 1)]
            return Resp(200, {"status_code": status})
        if cid.startswith("CAR"):
            n = self._carousel_seen
            self._carousel_seen += 1
            self.calls.append(("carousel_status", cid))
            status = self.carousel_statuses[min(n, len(self.carousel_statuses) - 1)]
            return Resp(200, {"status_code": status})
        raise AssertionError("قراءة مش متوقعة: %s" % url)


CFG = {"fb_page_id": "PAGE1", "fb_page_token": "TOK", "ig_user_id": "IGUSER"}
SLIDES = ["/tmp/s1.jpg", "/tmp/s2.jpg", "/tmp/s3.jpg"]
URLS = ["https://host.example/s1.jpg", "https://host.example/s2.jpg",
        "https://host.example/s3.jpg"]


def _run(http, **kw):
    sleeps = []
    rep = carousel_publish.instagram_carousel(
        {"title": "أذكار", "quote_text": "أذكار"}, SLIDES, cfg=CFG, http=http,
        dry_run=False, urls=URLS, log=lambda *a: None,
        sleep=lambda s: sleeps.append(s), poll_seconds=1, **kw)
    return rep, sleeps


class CarouselStatusTests(unittest.TestCase):
    def test_waits_for_carousel_container_before_publish(self):
        """الحل الأساسي: media_publish بعد ما الأب يوصل FINISHED، مش قبله."""
        http = FakeGraph(carousel_statuses=["IN_PROGRESS", "IN_PROGRESS", "FINISHED"])
        rep, sleeps = _run(http)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["media_id"], "MEDIA1")
        self.assertEqual(rep["carousel_status"], "FINISHED")
        self.assertEqual(rep["publish_attempts"], 1)
        kinds = [c[0] for c in http.calls]
        self.assertEqual(kinds.count("publish"), 1)
        # كل قراءات حالة الأب قبل النشر
        self.assertEqual(kinds[-2], "carousel_status")
        self.assertEqual(sleeps, [1, 1])

    def test_carousel_error_stops_before_publish(self):
        """حالة ERROR نهائية: مفيش نشر خالص، والخطأ بيقول الحالة والخطوة."""
        http = FakeGraph(carousel_statuses=["ERROR"])
        rep, _sleeps = _run(http)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["error"]["step"], "carousel_container_status")
        self.assertEqual(rep["error"]["status"], "ERROR")
        self.assertEqual([c[0] for c in http.calls].count("publish"), 0)

    def test_item_error_stops_before_carousel_container(self):
        http = FakeGraph(item_statuses=["ERROR"])
        rep, _sleeps = _run(http)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["error"]["step"], "poll")
        self.assertEqual(http.carousels, 0)

    def test_item_timeout_never_creates_the_carousel_container(self):
        http = FakeGraph(item_statuses=["IN_PROGRESS"])
        rep, _sleeps = _run(http, max_polls=2)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["error"]["step"], "poll")
        self.assertIn("الوقت", rep["error"]["message"])
        self.assertEqual(http.carousels, 0)

    def test_carousel_timeout_falls_back_to_publish_retry(self):
        """الأب لسه مش FINISHED بعد المهلة: منضيعش البوست، بنعيد النشر."""
        http = FakeGraph(carousel_statuses=["IN_PROGRESS"],
                         publish_responses=[Resp(400, NOT_READY),
                                            Resp(200, {"id": "MEDIA9"})])
        rep, _sleeps = _run(http, max_polls=2)
        self.assertTrue(rep["ok"], rep)
        self.assertEqual(rep["media_id"], "MEDIA9")
        self.assertEqual(rep["carousel_status"], "IN_PROGRESS")
        self.assertEqual(rep["publish_attempts"], 2)

    def test_not_ready_error_is_retried_up_to_the_limit(self):
        http = FakeGraph(publish_responses=[Resp(400, NOT_READY)])
        rep, _sleeps = _run(http, max_publish_attempts=3)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["publish_attempts"], 3)
        self.assertEqual(rep["error"]["code"], 9007)
        self.assertEqual(rep["error"]["subcode"], 2207027)
        self.assertEqual(rep["error"]["step"], "media_publish")
        self.assertEqual(http.publishes, 3)

    def test_definitive_publish_error_is_not_retried(self):
        """خطأ تاني (مش «مش جاهزة») معناه بلاش تكرار: محاولة واحدة وخلاص."""
        body = {"error": {"code": 100, "type": "OAuthException",
                          "message": "Invalid parameter"}}
        http = FakeGraph(publish_responses=[Resp(400, body)])
        rep, _sleeps = _run(http, max_publish_attempts=3)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["publish_attempts"], 1)
        self.assertEqual(rep["error"]["code"], 100)
        self.assertEqual(http.publishes, 1)

    def test_unreadable_status_is_not_treated_as_finished(self):
        """قراءة الحالة نفسها لو فشلت، مبنعتبرهاش جاهزة ولا نهائية."""

        class Broken(FakeGraph):
            def get(self, url, params=None, timeout=None):
                if (params or {}).get("fields") == "permalink":
                    return Resp(200, {"permalink": None})
                raise RuntimeError("network down")

        http = Broken()
        rep, _sleeps = _run(http, max_polls=2, max_publish_attempts=1)
        self.assertFalse(rep["ok"])
        self.assertEqual(rep["error"]["step"], "poll")
        self.assertIsNone(rep["error"]["status"])
        self.assertEqual(http.carousels, 0)


if __name__ == "__main__":
    unittest.main()
