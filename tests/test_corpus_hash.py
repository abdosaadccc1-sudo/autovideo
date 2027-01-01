"""بصمة نص القرآن: هيدر الحقوق مستثنى، وأسطر الآيات نفسها fail-closed.

تانزيل بتغيّر سطر الحقوق كل سنة (2007-2026 → 2007-2027)، وده كان بيقفل
الحارس على نص ما اتغيرش فيه حرف. البصمة بقت على أسطر الآيات بس.
"""
import hashlib
import os
import tempfile
import unittest

from autovideo.script import corpus

HEADER_A = "#  Tanzil Quran Text (Uthmani, Version 1.1)\n#  Copyright (C) 2007-2026 Tanzil Project\n"
HEADER_B = "#  Tanzil Quran Text (Uthmani, Version 1.1)\n#  Copyright (C) 2007-2027 Tanzil Project\n"
BODY = "1|1|بِسْمِ ٱللَّهِ\n1|2|ٱلْحَمْدُ لِلَّهِ\n"


class BodyDigestTests(unittest.TestCase):
    def test_the_header_does_not_change_the_digest(self):
        a = hashlib.sha256(corpus.body_bytes((HEADER_A + BODY).encode())).hexdigest()
        b = hashlib.sha256(corpus.body_bytes((HEADER_B + BODY).encode())).hexdigest()
        self.assertEqual(a, b)

    def test_a_changed_ayah_changes_the_digest(self):
        changed = BODY.replace("ٱلْحَمْدُ", "ٱلْحَمْد")
        a = hashlib.sha256(corpus.body_bytes((HEADER_B + BODY).encode())).hexdigest()
        b = hashlib.sha256(corpus.body_bytes((HEADER_B + changed).encode())).hexdigest()
        self.assertNotEqual(a, b)

    def test_blank_lines_and_comments_are_ignored(self):
        padded = "# note\n\n" + BODY + "\n\n# tail\n"
        self.assertEqual(corpus.body_bytes(padded.encode()), corpus.body_bytes(BODY.encode()))


class ReadQuranTests(unittest.TestCase):
    def _write(self, text):
        path = os.path.join(tempfile.mkdtemp(), "quran.txt")
        with open(path, "wb") as fh:
            fh.write(text.encode("utf-8"))
        return path

    def test_a_changed_ayah_is_refused(self):
        path = self._write(HEADER_B + BODY.replace("ٱلْحَمْدُ", "ٱلْحَمْد"))
        ayahs, why = corpus.read_quran(path)
        self.assertEqual(ayahs, {})
        self.assertIn("sha256", why)

    def test_two_headers_give_the_same_reason(self):
        # نفس المتن بهيدرين مختلفين: نفس سبب الرفض بالحرف، يعني الهيدر مش
        # هو اللي بيحكم على الملف.
        a = corpus.read_quran(self._write(HEADER_A + BODY))[1]
        b = corpus.read_quran(self._write(HEADER_B + BODY))[1]
        self.assertEqual(a, b)


if __name__ == "__main__":
    unittest.main()
