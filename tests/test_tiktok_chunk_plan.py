"""اختبار حساب تقسيم الرفع على TikTok من غير أي شبكة.

القواعد دي منقولة من Media Transfer Guide بتاع TikTok، قسم Chunk restrictions:
- total_chunk_count = video_size // chunk_size (بالتقريب لتحت)
- كل حتة من 5MB لـ64MB، والأخيرة ممكن تبقى أكبر من chunk_size لحد 128MB
- أصغر من 5MB تترفع كاملة، وأكبر من 64MB لازم حتت
- من 1 حتة لحد 1000 حتة، وبالترتيب
"""
import unittest

from autovideo.publish.tiktok_cli import (
    chunk_plan, MB, MIN_CHUNK, MAX_CHUNK, MAX_LAST_CHUNK, MAX_CHUNKS)


class ChunkPlanTest(unittest.TestCase):
    def plan(self, size):
        chunk, count = chunk_plan(size)
        # total_chunk_count = video_size // chunk_size (تقريب لتحت)
        self.assertEqual(
            count, max(1, size // chunk),
            "الحجم %d: العدد %d مش مساوي %d // %d" % (size, count, size, chunk))
        self.assertGreaterEqual(count, 1)
        self.assertLessEqual(count, MAX_CHUNKS)
        # مجموع الحتت لازم يساوي حجم الفيديو بالظبط
        sent = [chunk] * (count - 1) + [size - (count - 1) * chunk]
        self.assertEqual(sum(sent), size)
        if count == 1:
            # حتة واحدة = الفيديو كله (64MB أو أقل)
            self.assertEqual(chunk, size)
            self.assertLessEqual(size, MAX_CHUNK)
        else:
            # كل الحتت ما عدا الأخيرة: من 5MB لـ64MB
            self.assertGreaterEqual(chunk, MIN_CHUNK)
            self.assertLessEqual(chunk, MAX_CHUNK)
            # الأخيرة: من 5MB لـ128MB
            self.assertGreaterEqual(sent[-1], MIN_CHUNK)
            self.assertLessEqual(sent[-1], MAX_LAST_CHUNK)
        return chunk, count

    def test_under_the_whole_file_threshold(self):
        # 4MB: أصغر من 5MB، لازم تترفع كاملة
        self.assertEqual(self.plan(4 * MB), (4 * MB, 1))

    def test_at_the_minimum(self):
        # 5MB بالظبط: حتة واحدة
        self.assertEqual(self.plan(5 * MB), (5 * MB, 1))

    def test_at_the_chunking_threshold(self):
        # 64MB بالظبط: حتة واحدة، وchunk_size = video_size
        self.assertEqual(self.plan(64 * MB), (64 * MB, 1))

    def test_just_over_the_threshold(self):
        # 64MB + بايت واحد: أول حجم محتاج حتت
        size = 64 * MB + 1
        chunk, count = self.plan(size)
        self.assertEqual((chunk, count), (10 * MB, 6))
        self.assertEqual(size - (count - 1) * chunk, 14680065)

    def test_well_over_the_threshold(self):
        # 100,000,123 بايت: العدد = التقريب لتحت (9) مش لفوق (10)
        chunk, count = self.plan(100000123)
        self.assertEqual((chunk, count), (10 * MB, 9))
        self.assertEqual(100000123 - 8 * chunk, 16114043)

    def test_a_real_video_size(self):
        # فيديو ~300MB: 30 حتة، الأخيرة 10MB + 5 بايت
        size = 300 * MB + 5
        chunk, count = self.plan(size)
        self.assertEqual((chunk, count), (10 * MB, 30))
        self.assertEqual(size - 29 * chunk, 10 * MB + 5)

    def test_exact_multiple_has_no_tiny_tail(self):
        # 70MB = 7 × 10MB بالظبط: الأخيرة = chunk، مفيش حتة صغيرة
        chunk, count = self.plan(70 * MB)
        self.assertEqual((chunk, count), (10 * MB, 7))
        self.assertEqual(70 * MB - 6 * chunk, chunk)

    def test_a_band_of_sizes_never_breaks_the_rules(self):
        sizes = [1, 5 * MB - 1, 5 * MB, 5 * MB + 1, 20 * MB, 63 * MB,
                 64 * MB - 1, 64 * MB, 64 * MB + 1, 65 * MB, 69 * MB,
                 70 * MB + 7, 99 * MB, 100 * MB, 128 * MB, 200 * MB + 3,
                 512 * MB, 1024 * MB, 4 * 1024 * MB]
        for size in sizes:
            with self.subTest(size=size):
                self.plan(size)

    def test_every_size_in_a_dense_band_is_legal(self):
        # كل حجم من 63MB لـ70MB بايت ببايت: مفيش حتة أخيرة أصغر من 5MB
        for size in range(63 * MB, 70 * MB, 7919):
            with self.subTest(size=size):
                self.plan(size)

    def test_zero_is_rejected(self):
        with self.assertRaises(ValueError):
            chunk_plan(0)


if __name__ == "__main__":
    unittest.main()
