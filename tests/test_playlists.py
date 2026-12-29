#!/usr/bin/env python3
"""playlists: تسجيل كل فيديو في قائمة عائلته على يوتيوب.

القاعدة اللي بتتحرس هنا: القائمة عمرها ما توقف نشر. أي فشل بيرجع ok=False،
والرفع اللي نجح قبلها بيفضل ناجح.
"""
import unittest

import helpers

from autovideo.publish import playlists as P


class MappingTests(unittest.TestCase):
    def test_family_strips_slot_hour(self):
        self.assertEqual(P.family("adhkar@05:30"), "adhkar")
        self.assertEqual(P.family("video"), "video")
        self.assertEqual(P.family(None), "")

    def test_playlist_name_per_family(self):
        self.assertEqual(P.playlist_name("adhkar@17:30"), "أذكار المسلم")
        self.assertEqual(P.playlist_name("quran@06:30"), "تلاوات وخواطر قرآنية")
        self.assertEqual(P.playlist_name("quotes@07:30"), "حِكَم وأقوال")
        self.assertEqual(P.playlist_name("story@20:00"), "حكايات النور")

    def test_unknown_family_falls_back(self):
        self.assertEqual(P.playlist_name("something_new"), P.DEFAULT_NAME)
        self.assertEqual(P.playlist_name(None), P.DEFAULT_NAME)


class FilingTests(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.http = helpers.FakeRequests()

    def _file(self, **kw):
        return P.file_video(kw.pop("job", {"kind": "adhkar@05:30", "video_id": "vid1"}),
                            headers={"Authorization": "Bearer t"},
                            http=self.http, log=self.log.append, **kw)

    def test_creates_playlist_then_inserts(self):
        def get(url, **k):
            if url.endswith("/playlists"):
                return helpers.FakeResponse(200, {"items": []})
            return helpers.FakeResponse(200, {"items": []})   # playlistItems.list
        self.http.get_fn = get
        self.http.post_fn = lambda url, **k: (
            helpers.FakeResponse(200, {"id": "PL1"}) if url.endswith("/playlists")
            else helpers.FakeResponse(200, {"id": "PI1"}))
        res = self._file()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["playlist_id"], "PL1")
        self.assertEqual(res["name"], "أذكار المسلم")
        self.assertIn(("post", P.API + "/playlistItems"), self.http.calls)

    def test_reuses_existing_playlist(self):
        self.http.get_fn = lambda url, **k: (
            helpers.FakeResponse(200, {"items": [{"id": "PLOLD",
                                                  "snippet": {"title": "أذكار المسلم"}}]})
            if url.endswith("/playlists") else helpers.FakeResponse(200, {"items": []}))
        self.http.post_fn = lambda url, **k: helpers.FakeResponse(200, {"id": "PI1"})
        res = self._file()
        self.assertTrue(res["ok"], res)
        self.assertEqual(res["playlist_id"], "PLOLD")
        self.assertNotIn(("post", P.API + "/playlists"), self.http.calls)

    def test_skips_insert_when_already_listed(self):
        self.http.get_fn = lambda url, **k: (
            helpers.FakeResponse(200, {"items": [{"id": "PL1", "snippet": {"title": "أذكار المسلم"}}]})
            if url.endswith("/playlists") else helpers.FakeResponse(200, {"items": [{"id": "x"}]}))
        res = self._file()
        self.assertTrue(res["ok"], res)
        self.assertNotIn(("post", P.API + "/playlistItems"), self.http.calls)

    def test_list_read_failure_writes_nothing(self):
        # مش عارفين القائمة موجودة ولا لأ: مفيش إنشاء ومفيش إضافة
        self.http.get_fn = lambda url, **k: helpers.FakeResponse(403, {"error": "quota"})
        res = self._file()
        self.assertFalse(res["ok"])
        self.assertTrue(res["reason"].startswith("list_failed"), res)
        self.assertEqual([c for c in self.http.calls if c[0] == "post"], [])

    def test_incomplete_pagination_writes_nothing(self):
        # كل صفحة بتقول فيه صفحة بعدها: مش عارفين، فمفيش إنشاء
        self.http.get_fn = lambda url, **k: helpers.FakeResponse(
            200, {"items": [], "nextPageToken": "more"})
        res = self._file()
        self.assertFalse(res["ok"])
        self.assertTrue(res["reason"].startswith("list_failed"), res)
        self.assertIn("more pages", res["reason"])
        self.assertEqual([c for c in self.http.calls if c[0] == "post"], [])
        # ٣ صفحات بالظبط (MAX_PAGES) وبعدها وقف
        self.assertEqual(len([c for c in self.http.calls if c[0] == "get"]), P.MAX_PAGES)

    def test_item_check_failure_writes_nothing(self):
        # القائمة معروفة، بس فحص «الفيديو موجود؟» فشل: مفيش إضافة على شك
        def get(url, **k):
            if url.endswith("/playlists"):
                return helpers.FakeResponse(200, {"items": [{"id": "PL1",
                                                            "snippet": {"title": "أذكار المسلم"}}]})
            return helpers.FakeResponse(500, {})
        self.http.get_fn = get
        self.http.post_fn = lambda url, **k: helpers.FakeResponse(200, {"id": "PI1"})
        res = self._file()
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "insert_failed")
        self.assertEqual([c for c in self.http.calls if c[0] == "post"], [])

    def test_network_exception_never_raises(self):
        def boom(url, **k):
            raise RuntimeError("network down")
        self.http.get_fn = boom
        res = self._file()
        self.assertFalse(res["ok"])
        self.assertIn("RuntimeError", res["reason"])

    def test_disabled_by_config(self):
        res = self._file(cfg={"playlist_filing": False})
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "disabled")
        self.assertEqual(self.http.calls, [])

    def test_no_video_id_is_a_noop(self):
        res = P.file_video({"kind": "video"}, headers={"Authorization": "Bearer t"},
                           http=self.http, log=self.log.append)
        self.assertFalse(res["ok"])
        self.assertEqual(res["reason"], "no_video_id")
        self.assertEqual(self.http.calls, [])


if __name__ == "__main__":
    unittest.main()
