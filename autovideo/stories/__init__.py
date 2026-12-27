"""حكايات النور: حلقات القصص (سكربت + صوت + رندر) جوّه مشروع autovideo.

المسار: script_gen (Gemini + الحارس الشرعي) -> voice (صوت المشروع) -> render
(Playwright + ffmpeg) -> episode (الملف النهائي).

النشر على يوتيوب بقى من .github/workflows/story-publish.yml اللي بيحمّل
التوكنات من الأسرار على config.json قبل الرفع.
"""
