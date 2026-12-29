"""جدول السلوتات في ops/scheduler/worker.js: المحتوى الصح لكل موعد.

باگ محتوى مؤكد: سلوت 05:30 كان بيبعت adhkar من غير adhkar_category، والافتراضي
في pipelines.yml هو "2"، ورقم 2 في adhkar/auto.py هو «أذكار الاستيقاظ من النوم» —
يعني أذكار الصبح كانت بتنشر أذكار الاستيقاظ. الاختبارات دي بتثبّت الجدول.
"""
import os
import re
import unittest

from autovideo.carousel import auto

WORKER = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                      "ops", "scheduler", "worker.js")


def _slots():
    src = open(WORKER, encoding="utf-8").read()
    out = {}
    for m in re.finditer(r'\{\s*utc:\s*"([\d:]+)",\s*cairo:\s*"([\d:]+)"[^\n]*\},', src):
        line = m.group(0)
        out[m.group(2)] = {
            "utc": m.group(1),
            "line": line,
            "workflow": re.search(r'workflow:\s*(null|"[^"]+")', line).group(1),
            "inputs": line,
        }
    return src, out


class SlotContentTests(unittest.TestCase):
    def setUp(self):
        self.src, self.slots = _slots()

    def test_morning_adhkar_is_the_reel_with_the_morning_category(self):
        # ٢٩ ديسمبر: التصميم المعتمد (غلاف + كرتين + تلاوة الروم ١٧–٢٠) بيتولد
        # في مسار adhkar مش الكاروسيل، فسلوت ٠٥:٣٠ بقى يبعته صريح بتصنيف 0.
        # ١٧:٠٠ و٢٢:٠٠ لازم يستخدما نفس مسار الأذكار مع تصنيف منفصل.
        slot = self.slots["05:30"]
        self.assertIn('pipeline: "adhkar"', slot["inputs"])
        self.assertIn('adhkar_category: "0"', slot["inputs"])
        self.assertIn('publish: "true"', slot["inputs"])
        self.assertEqual(auto.SLOT_HOURS.get(5), ("adhkar", 0),
                         "05:30 = أذكار الصباح (تصنيف 0)")

    def test_bedtime_dua_is_the_sleep_category(self):
        slot = self.slots["22:00"]
        self.assertIn('pipeline: "adhkar"', slot["inputs"])
        self.assertIn('adhkar_category: "1"', slot["inputs"])
        self.assertIn('publish: "true"', slot["inputs"])
        self.assertEqual(auto.SLOT_HOURS.get(22), ("adhkar", 1),
                         "22:00 دعاء قبل النوم = تصنيف 1")

    def test_0730_is_quotes(self):
        self.assertIn('pipeline: "quotes"', self.slots["07:30"]["inputs"])

    def test_evening_adhkar_has_a_category_too(self):
        slot = self.slots["17:00"]
        self.assertIn('pipeline: "adhkar"', slot["inputs"])
        self.assertIn('adhkar_category: "0"', slot["inputs"])
        self.assertIn('publish: "true"', slot["inputs"])
        self.assertEqual(auto.SLOT_HOURS.get(17), ("adhkar", 0),
                         "17:00 أذكار المساء = تصنيف 0")

    def test_every_adhkar_slot_names_its_category(self):
        for cairo, slot in self.slots.items():
            if 'pipeline: "adhkar"' in slot["inputs"]:
                self.assertIn("adhkar_category:", slot["inputs"],
                              "%s أذكار من غير تصنيف صريح" % cairo)

    def test_the_worker_refuses_adhkar_without_a_category(self):
        src = self.src
        self.assertIn("function missingAdhkarCategory", src)
        idx = src.find("async function dispatch")
        window = src[idx:idx + 400]
        self.assertIn("missingAdhkarCategory(entry)", window,
                      "الحارس لازم يتنفذ قبل أي dispatch")

    def test_the_guard_really_refuses(self):
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node مش متاح")
        script = (
            "const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');"
            "const m=src.match(/function missingAdhkarCategory[\\s\\S]*?\\n}/);"
            "eval(m[0]);"
            "console.log(JSON.stringify(["
            "missingAdhkarCategory({cairo:'05:30',label:'أذكار الصبح',inputs:{pipeline:'adhkar'}}),"
            "missingAdhkarCategory({cairo:'05:30',label:'أذكار الصبح',inputs:{pipeline:'adhkar',adhkar_category:'0'}}),"
            "missingAdhkarCategory({cairo:'06:30',label:'فيديو',inputs:{publish:'true'}})"
            "]));")
        out = subprocess.check_output([node, "-e", script, WORKER], text=True)
        refused, ok, other = __import__("json").loads(out)
        self.assertTrue(refused and "adhkar_category" in refused)
        self.assertIsNone(ok)
        self.assertIsNone(other)

    def test_carousel_slot_is_wired(self):
        slot = self.slots["15:00"]
        self.assertEqual(slot["workflow"], '"pipelines.yml"')
        self.assertIn('pipeline: "carousel"', slot["inputs"])
        # publish:true من 2026-12-27 — عبود وافق على الشكل الجديد (ستايل e)
        # وقال «من التشغيل الجاي»، فالبوابة اتشالت.
        self.assertIn('publish: "true"', slot["inputs"])

    def test_unbuilt_slots_are_removed_instead_of_staying_dead(self):
        """10:00 و20:00 و21:00 اتشالوا من الجدول (issues #54 و#55 و#56).

        البند بـworkflow: null مكان بيترجع skip_no_pipeline كل يوم، فالجدول
        كان بيبان ١٠ مواعيد وفيه ٧ بس. أي سلوت جديد مايتضافش غير بمسار.
        """
        for cairo in ("10:00", "20:00", "21:00"):
            self.assertNotIn(cairo, self.slots, cairo)

    def test_every_carousel_slot_carries_its_slot_hour(self):
        """ساعة السلوت لازم تتبعت مع الـdispatch، وإلا النوع يتبع ساعة البدء.

        ٠٥:٣٠ مش كاروسيل خلاص (بقى مسار adhkar)، فمالوش slot_hour.
        """
        for cairo, hour in (("15:00", "15"),):
            self.assertIn('slot_hour: "%s"' % hour, self.slots[cairo]["inputs"],
                          cairo)


if __name__ == "__main__":
    unittest.main()


class PublishAtTests(unittest.TestCase):
    """publishAtFor: الطابع لازم يطلع يوم السلوت، مش بعده بيوم.

    الباگ: المقارنة كانت `<=`، ولحظة الإطلاق في مسار التجهيز كانت هي السلوت
    نفسه، فالمقارنة طلعت مساوية والكود زوّد يوم. النتيجة: سجل بتاريخ ٢٩ بدل ٢٨،
    والبوابة بتدور على ٢٨ فماتلاقيهوش وتتخطى النشر في صمت.
    """

    def _call(self, cases):
        import json
        import shutil
        import subprocess
        node = shutil.which("node")
        if not node:
            self.skipTest("node مش متاح")
        script = (
            "const fs=require('fs');const src=fs.readFileSync(process.argv[1],'utf8');"
            "const cut=src.indexOf('async function dispatch');"
            "const api=eval(src.slice(0,cut)+'; ({SCHEDULE, publishAtFor})');"
            "const cases=JSON.parse(process.argv[2]);"
            "const out=cases.map(c=>{const s=api.SCHEDULE.find(e=>e.utc===c.utc);"
            "return api.publishAtFor(s, new Date(c.fired));});"
            "console.log(JSON.stringify(out));")
        res = subprocess.check_output([node, "-e", script, WORKER, json.dumps(cases)], text=True)
        return __import__("json").loads(res)

    def test_prep_for_the_morning_slot_lands_tomorrow_not_the_day_after(self):
        out = self._call([{"utc": "06:30", "fired": "2026-12-27T20:30:00Z"}])
        self.assertEqual(out, ["2026-12-28 08:30"])

    def test_prep_for_the_evening_slot_stays_tonight(self):
        out = self._call([{"utc": "20:00", "fired": "2026-12-27T10:00:00Z"}])
        self.assertEqual(out, ["2026-12-27 22:00"])

    def test_a_normal_publish_keeps_its_own_day(self):
        out = self._call([{"utc": "06:30", "fired": "2026-12-28T06:30:00Z"}])
        self.assertEqual(out, ["2026-12-28 08:30"])

    def test_the_prep_branch_passes_the_cron_time_not_the_slot(self):
        src = open(WORKER, encoding="utf-8").read()
        idx = src.find("entry.inputs.mode = \"prep\"")
        self.assertGreater(idx, 0)
        window = src[idx:idx + 500]
        self.assertIn("publishAtFor(prep, fired)", window)
        self.assertNotIn("PREP_LEAD_MIN * 60 * 1000));", window)
