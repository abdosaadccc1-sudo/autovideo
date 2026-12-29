#!/usr/bin/env python3
"""faster-whisper: تفريغ على CPU، استيراد مؤجل، فشل مقفول، وSRT صحيح."""
import os
import tempfile
import unittest

import helpers  # noqa: F401

from autovideo.script import transcribe


def quiet(*a, **k):
    pass


class FakeSegment:
    def __init__(self, start, end, text):
        self.start = start
        self.end = end
        self.text = text


class FakeInfo:
    language = "ar"
    language_probability = 0.98
    duration = 12.5


class FakeModel:
    def __init__(self, segments=None, boom=None):
        self.segments = segments or []
        self.boom = boom
        self.calls = []

    def transcribe(self, path, language=None, vad_filter=None):
        self.calls.append({"path": path, "language": language, "vad": vad_filter})
        if self.boom:
            raise self.boom
        return iter(self.segments), FakeInfo()


class ModelFactory:
    def __init__(self, model=None, boom=None):
        self.model = model or FakeModel()
        self.boom = boom
        self.args = None

    def __call__(self, *a, **k):
        self.args = (a, k)
        if self.boom:
            raise self.boom
        return self.model


class TimestampTests(unittest.TestCase):
    def test_zero(self):
        self.assertEqual(transcribe.format_timestamp(0), "00:00:00,000")

    def test_millis_are_rounded_not_truncated(self):
        self.assertEqual(transcribe.format_timestamp(1.2345), "00:00:01,235")

    def test_hours_roll_over(self):
        self.assertEqual(transcribe.format_timestamp(3661.5), "01:01:01,500")

    def test_a_negative_is_clamped(self):
        self.assertEqual(transcribe.format_timestamp(-3), "00:00:00,000")

    def test_garbage_becomes_zero(self):
        self.assertEqual(transcribe.format_timestamp(None), "00:00:00,000")


class SegmentTests(unittest.TestCase):
    def test_segments_are_cleaned_and_sorted(self):
        raw = [FakeSegment(5.0, 6.0, "  التاني  "), FakeSegment(1.0, 2.0, "الأول")]
        segments = transcribe.clean_segments(raw)
        self.assertEqual([s["text"] for s in segments], ["الأول", "التاني"])
        self.assertEqual(segments[0]["start"], 1.0)

    def test_an_empty_text_segment_is_dropped(self):
        raw = [FakeSegment(1.0, 2.0, "   "), FakeSegment(2.0, 3.0, "كلام")]
        self.assertEqual(len(transcribe.clean_segments(raw)), 1)

    def test_a_segment_without_a_start_is_dropped(self):
        self.assertEqual(transcribe.clean_segments([{"text": "بلا وقت"}]), [])

    def test_an_end_before_the_start_is_clamped(self):
        segments = transcribe.clean_segments([FakeSegment(4.0, 2.0, "كلام")])
        self.assertEqual(segments[0]["end"], 4.0)

    def test_srt_numbers_from_one_and_keeps_order(self):
        segments = transcribe.clean_segments([FakeSegment(0.0, 1.5, "أول"),
                                              FakeSegment(1.5, 3.0, "تاني")])
        srt = transcribe.to_srt(segments)
        self.assertTrue(srt.startswith("1\n00:00:00,000 --> 00:00:01,500\nأول"))
        self.assertIn("\n\n2\n00:00:01,500 --> 00:00:03,000\nتاني", srt)

    def test_empty_segments_give_empty_srt(self):
        self.assertEqual(transcribe.to_srt([]), "")

    def test_text_joins_the_segments(self):
        segments = [{"start": 0, "end": 1, "text": "أ"}, {"start": 1, "end": 2, "text": "ب"}]
        self.assertEqual(transcribe.to_text(segments), "أ ب")


class TranscribeTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.file = os.path.join(self.tmp.name, "clip.mp4")
        with open(self.file, "wb") as f:
            f.write(b"\x00")

    def test_a_full_run_returns_the_segments(self):
        model = FakeModel([FakeSegment(0.0, 1.0, "السلام عليكم")])
        factory = ModelFactory(model)
        result = transcribe.transcribe(self.file, model_factory=factory, log=quiet,
                                       download_root=self.tmp.name)
        self.assertEqual(result["text"], "السلام عليكم")
        self.assertEqual(result["language"], "ar")
        self.assertEqual(result["model"], "small")
        self.assertEqual(model.calls[0]["vad"], True, "VAD مفعّل")

    def test_the_model_gets_cpu_int8_by_default(self):
        factory = ModelFactory(FakeModel([FakeSegment(0.0, 1.0, "كلام")]))
        transcribe.transcribe(self.file, model_factory=factory, log=quiet,
                              download_root=self.tmp.name)
        args, kwargs = factory.args
        self.assertEqual(kwargs["device"], "cpu")
        self.assertEqual(kwargs["compute_type"], "int8")

    def test_a_missing_file_is_none(self):
        self.assertIsNone(transcribe.transcribe(
            os.path.join(self.tmp.name, "nope.mp4"), model_factory=ModelFactory(),
            log=quiet))

    def test_an_empty_path_is_none(self):
        self.assertIsNone(transcribe.transcribe("", model_factory=ModelFactory(),
                                                log=quiet))

    def test_no_speech_is_none(self):
        self.assertIsNone(transcribe.transcribe(
            self.file, model_factory=ModelFactory(FakeModel([])), log=quiet,
            download_root=self.tmp.name))

    def test_a_model_that_fails_to_load_is_none(self):
        factory = ModelFactory(boom=RuntimeError("no model"))
        self.assertIsNone(transcribe.transcribe(self.file, model_factory=factory,
                                                log=quiet,
                                                download_root=self.tmp.name))

    def test_a_transcribe_error_is_none(self):
        factory = ModelFactory(FakeModel(boom=RuntimeError("boom")))
        self.assertIsNone(transcribe.transcribe(self.file, model_factory=factory,
                                                log=quiet,
                                                download_root=self.tmp.name))

    def test_without_the_package_it_says_so_and_returns_none(self):
        lines = []
        if transcribe.available():
            self.skipTest("faster-whisper متثبت في البيئة دي")
        self.assertIsNone(transcribe.transcribe(self.file, log=lines.append))
        self.assertTrue(any("مش متثبتة" in line for line in lines))

    def test_the_cache_dir_honours_the_env(self):
        old = os.environ.get("AV_WHISPER_DIR")
        os.environ["AV_WHISPER_DIR"] = self.tmp.name
        try:
            self.assertEqual(transcribe.cache_dir(), os.path.abspath(self.tmp.name))
        finally:
            if old is None:
                os.environ.pop("AV_WHISPER_DIR", None)
            else:
                os.environ["AV_WHISPER_DIR"] = old


if __name__ == "__main__":
    unittest.main()
