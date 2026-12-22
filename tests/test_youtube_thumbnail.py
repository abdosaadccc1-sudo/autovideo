import os, sys, tempfile, unittest
sys.path.insert(0, "/tmp/avnew"); sys.path.insert(0, "/tmp/avnew/tests")
import helpers
from helpers import FakeRequests, FakeResponse
from autovideo.publish import youtube


class ThumbTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.http = FakeRequests()
        self.img = helpers.temp_video(self.tmp.name, "thumb.jpg")

    def tearDown(self):
        self.tmp.cleanup()

    def test_success(self):
        self.http.post_fn = lambda url, **k: FakeResponse(200, {})
        ok = youtube.set_thumbnail({"title": "t"}, "vid", lambda j: self.img,
                                   headers_fn=lambda: {"Authorization": "Bearer x"},
                                   http=self.http)
        self.assertTrue(ok)
        self.assertEqual(self.http.calls[0][0], "post")

    def test_missing_image_is_false_and_sends_nothing(self):
        ok = youtube.set_thumbnail({"title": "t"}, "vid", lambda j: None,
                                   headers_fn=lambda: {}, http=self.http)
        self.assertFalse(ok)
        self.assertEqual(self.http.calls, [])

    def test_rejection_is_false(self):
        self.http.post_fn = lambda url, **k: FakeResponse(403, {}, text="no")
        self.assertFalse(youtube.set_thumbnail({"title": "t"}, "vid", lambda j: self.img,
                                               headers_fn=lambda: {}, http=self.http))

    def test_generator_exception_is_swallowed(self):
        def boom(job):
            raise RuntimeError("draw failed")
        self.assertFalse(youtube.set_thumbnail({"title": "t"}, "vid", boom,
                                               headers_fn=lambda: {}, http=self.http))


if __name__ == "__main__":
    unittest.main(verbosity=2)
