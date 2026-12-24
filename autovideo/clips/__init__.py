"""مقاطع قصيرة من الفيديو النهائي: ريلز وشورتس وتيك توك.

الفكرة: حد إنستجرام (60 ثانية) مش حيطة، هو قناة توزيع. الفيديو الطويل
بيتقطع 3-5 مقاطع عمودية 15-45 ثانية، حدودها على نهايات الجمل وبدايات
المشاهد، وأول ثلاث ثواني فيها جملة كاملة تصلح خطّاف.

المسؤوليات مفصولة عمدًا:
- select.py   : اختيار الحدود (حساب بحت، بيتختبر من غير ffmpeg)
- timeline.py : أوقات الجمل من vtt المشاهد + أوقات الدمج
- render.py   : القص والتكبير العمودي وحرق الترجمة
- config.py   : مفاتيح config.json وقيمها الافتراضية

المرحلة دي بتعمل الملفات وبتسجّلها في job["clips"] وخلاص: النشر هو اللي
بيقرر يبعتها فين. instagram.py بياخد منها مقطع بدل ما يتخطى الفيديو الطويل.
"""
from autovideo.clips.config import (DEFAULTS, ClipConfig, from_config,
                                    ig_clips_enabled, ig_max_seconds)
from autovideo.clips.render import build, reel_clip, render_clip
from autovideo.clips.select import (ClipPlan, Cue, Selection, Sentence,
                                    choose_clips)
from autovideo.clips.timeline import (parse_vtt, sentences_from_cues,
                                      sentences_from_scenes, timeline_from_job)

__all__ = [
    "DEFAULTS", "ClipConfig", "from_config", "ig_clips_enabled",
    "ig_max_seconds",
    "build", "reel_clip", "render_clip",
    "ClipPlan", "Cue", "Selection", "Sentence", "choose_clips",
    "parse_vtt", "sentences_from_cues", "sentences_from_scenes", "timeline_from_job",
]
