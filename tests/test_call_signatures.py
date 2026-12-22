#!/usr/bin/env python3
"""نداءات دوال الحزمة لازم تطابق تعريفاتها.

الحالة اللي الملف ده اتولد منها: `pipeline/build.py` كان بينادي `notify("نص")`
في أربع مواضع، بينما `notify(title, msg, ...)`. الكود بيترجم عادي (compile)
وكل الاختبارات بتعدي، وأول مهمة حقيقية بتفشل بعد أربع دقايق شغل بـ
`TypeError: notify() missing 1 required positional argument: 'msg'`.

الفحص ثابت (AST) ومش بيعتمد على أي شبكة أو ملفات إعدادات.
"""
import ast
import inspect
import os
import unittest

import callcheck
import helpers  # noqa: F401

from autovideo import notify as notify_mod

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(BASE, "autovideo")


class PackageCallsTests(unittest.TestCase):
    def test_every_call_matches_its_signature(self):
        problems, checked, skipped = callcheck.scan(callcheck.collect(PKG))
        # لو الـ resolver باظ وبدأ يتخطى كل حاجة، الاختبار لازم يفشل مش يعدي فاضي.
        self.assertGreater(checked, 500,
                           "عدد النداءات المفحوصة قل عن المتوقع: %d" % checked)
        self.assertEqual(problems, [], "\n".join(problems))

    def test_notify_is_always_called_with_a_title_and_a_message(self):
        offenders = []
        for mod, (path, text) in callcheck.collect(PKG).items():
            tree = ast.parse(text, path)
            for n in ast.walk(tree):
                if not isinstance(n, ast.Call):
                    continue
                f = n.func
                name = f.id if isinstance(f, ast.Name) else (
                    f.attr if isinstance(f, ast.Attribute) else None)
                if name != "notify":
                    continue
                kws = [k.arg for k in n.keywords]
                if len(n.args) >= 2 or {"title", "msg"} <= set(kws):
                    continue
                offenders.append("%s:%d" % (path, n.lineno))
        self.assertEqual(offenders, [], "نداءات notify ناقصة: " + ", ".join(offenders))

    def test_notify_signature_still_starts_with_title_and_msg(self):
        params = list(inspect.signature(notify_mod.notify).parameters)
        self.assertEqual(params[:2], ["title", "msg"])


class CheckerItselfTests(unittest.TestCase):
    """الفحص نفسه لازم يمسك الأخطاء، وإلا الاختبار اللي فوق بيعدي على الفاضي."""

    def scan(self, src):
        return callcheck.scan({"autovideo.fake": ("fake.py", src)})[0]

    def test_correct_calls_pass(self):
        self.assertEqual(
            self.scan("def f(a, b=1):\n    pass\n\nf(1)\nf(1, b=2)\nf(a=1, b=2)\n"), [])

    def test_missing_argument_is_caught(self):
        problems = self.scan("def f(a, b):\n    pass\n\nf(1)\n")
        self.assertTrue(any("missing required" in p for p in problems), problems)

    def test_unexpected_keyword_is_caught(self):
        problems = self.scan("def f(a, b=1):\n    pass\n\nf(1, c=2)\n")
        self.assertTrue(any("unexpected keyword" in p for p in problems), problems)

    def test_too_many_positional_is_caught(self):
        problems = self.scan("def f(a):\n    pass\n\nf(1, 2)\n")
        self.assertTrue(any("too many positional" in p for p in problems), problems)

    def test_duplicate_value_is_caught(self):
        problems = self.scan("def f(a, b=1):\n    pass\n\nf(1, a=2)\n")
        self.assertTrue(any("both positionally and by keyword" in p for p in problems),
                        problems)

    def test_self_method_call_is_checked(self):
        problems = self.scan("class C:\n    def m(self, a):\n        pass\n\n"
                             "    def go(self):\n        self.m()\n")
        self.assertTrue(any("missing required" in p for p in problems), problems)

    def test_instance_method_call_is_checked(self):
        problems = self.scan("class C:\n    def m(self, a):\n        pass\n\n"
                             "def go():\n    c = C()\n    c.m()\n")
        self.assertTrue(any("missing required" in p for p in problems), problems)

    def test_module_attribute_call_is_checked(self):
        problems = callcheck.scan({
            "autovideo.a": ("a.py", "def f(a, b):\n    pass\n"),
            "autovideo.b": ("b.py", "from autovideo import a\n\na.f(1)\n"),
        })[0]
        self.assertTrue(any("missing required" in p for p in problems), problems)


if __name__ == "__main__":
    unittest.main()
