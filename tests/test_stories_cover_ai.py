import unittest
from types import SimpleNamespace

from autovideo.stories.cover_ai import cover_prompt, scene_for


class StoryCoverArtDirectionTests(unittest.TestCase):
    def test_solomon_story_gets_specific_cartoon_scene(self):
        doc = SimpleNamespace(
            title="سيدنا سليمان والهدهد",
            sections=[("المملكة", ["مر الهدهد فوق قصر سيدنا سليمان ورأى مملكة سبأ."])],
        )
        prompt = cover_prompt(doc)
        self.assertIn("hoopoe bird", prompt)
        self.assertIn("tiny ant", prompt)
        self.assertIn("cinematic storybook cartoon illustration", prompt)
        self.assertIn("completely featureless smooth faces", prompt)
        self.assertIn("no text", prompt)

    def test_moses_story_gets_parted_sea_scene(self):
        doc = SimpleNamespace(
            title="قصة سيدنا موسى وفرعون",
            sections=[("البحر", ["وقف موسى أمام البحر بالعصا."])],
        )
        prompt = cover_prompt(doc)
        self.assertIn("miraculous parted sea", prompt)
        self.assertIn("subtly stylized 3D animation look", prompt)


    def test_scene_in_later_story_section_is_used(self):
        doc = SimpleNamespace(
            title="حكاية طويلة",
            sections=[
                ("المقدمة", ["بدأت الحكاية في قرية قديمة."]),
                ("الحدث", ["وصل موسى إلى البحر ووقف أمام الماء."]),
            ],
        )
        prompt = cover_prompt(doc)
        self.assertIn("miraculous parted sea", prompt)

    def test_fallback_still_uses_cartoon_direction(self):
        doc = SimpleNamespace(title="قصة جديدة", sections=[])
        prompt = cover_prompt(doc)
        self.assertIn("premium cinematic storybook cartoon illustration", prompt)
        self.assertIn("16:9 landscape", prompt)


if __name__ == "__main__":
    unittest.main()
