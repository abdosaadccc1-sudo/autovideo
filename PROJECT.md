
## تعديلات 23 نوفمبر 2026 (patch3)
- build_desc بتحسب مدة intro.mp4 في توقيت الفصول وتضيف 0:00 المقدمة
- make_thumb: صورة مصغرة من أول مشهد + عنوان الموضوع بخط أصفر (arabic-reshaper + PIL)
- الوصف فيه دعوة للاشتراك + channel_url من config.json
- برومبت التاجات والوصف اتحسّن (عبارات بحث حقيقية)
- نسخة احتياطية قبل التعديل: auto_video.bak9
- الرفع المكرر القديم: غالبًا reset يدوي للـ state مش عيب في الكود

## patch5-7 (23 نوفمبر 2026)
- ترجمة محروقة على الفيديو: edge-tts vtt + ffmpeg subtitles، شكل أصفر حجم 22 (sub_style في config.json)
- موسيقى خلفية: ~/autovideo/music.mp3 (Dreaming Of Sun - leberch من Pixabay) بتتكرر وبتنزل تلقائيا تحت الصوت (sidechaincompress)
- music_vol=0.6 و music=false بيوقفها
- نسخ احتياطية: auto_video.bak11 و bak12 و bak13
- لو الترجمة او الموسيقى فشلت السكريبت بيكمل من غيرها

## patch8-9 (23 نوفمبر 2026)
- قفل .lock يمنع تشغيلتين في نفس الوقت
- اشعار تيليجرام فيه العنوان ورابط youtu.be ورابط Studio
- fact_check: مراجعة حقائق ثانية بـ Gemini قبل التصوير (fact_check=false في config.json بيوقفها)
- نسخ احتياطية: auto_video.bak14 و bak15
