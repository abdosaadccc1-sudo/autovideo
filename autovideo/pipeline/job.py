"""إنشاء المهمة: موضوع جديد أو إعادة إنتاج فيديو قديم، وسياسة التسليم.

كل ما بيلمس الشبكة أو الملفات بيدخل كدالة من برّه (gemini_fn, wipe_fn,
thumb_bg_fn)، عشان الملف ده يفضل قابل للاختبار من غير نت.
"""
import json
import os
import re
import time

from autovideo import config
from autovideo import history
from autovideo.errors import PermanentError, QuotaStop
from autovideo.media.images import style_for as image_style
from autovideo.pipeline import length
from autovideo.script import factcheck, pending, religious, suggest, topics, writer


def delivery_policy(job, custom=None):
    """مين مطلوب النشر عليه في المهمة دي، وهل نحفظ نسخة محلية."""
    custom = config.CUSTOM_CFG if custom is None else custom
    required = job.get("required_uploads")
    if not isinstance(required, dict):
        required = {
            "yt": bool(custom.get("upload_yt", True)),
            "fb": bool(custom.get("upload_facebook", False)),
            "tt": bool(custom.get("upload_tiktok", False)),
            "ig": bool(custom.get("upload_instagram", False)),
        }
        job["required_uploads"] = required
    job["save_local_required"] = bool(job.get("save_local_required",
                                             custom.get("save_local", True)))
    return required


def minutes(custom, cfg=None):
    """مدة الفيديو: من الكرون (AV_SCHED) من schedule.json، وإلا من إعدادات اللوحة."""
    cfg = config.CFG if cfg is None else cfg
    if os.environ.get("AV_SCHED"):
        try:
            with open(os.path.join(config.BASE, "schedule.json"), encoding="utf-8") as f:
                d = json.load(f)
            import time as _t
            e = (d.get("days") or {}).get(str((_t.localtime().tm_wday + 1) % 7)) or {}
            m = float(e.get("mins") or 0)
            if m > 0:
                return m
        except Exception:
            pass
    return custom.get("minutes")


def scenes_for(minutes, cfg=None):
    """عدد المشاهد من ثواني المشهد المطلوبة (scene_secs)، مع سقف أمان.

    الافتراضي 11 ثانية للصورة، وسقف max_scenes عشان إعداد غلط ما يطلبش 300 مشهد.
    """
    cfg = config.CFG if cfg is None else cfg
    try:
        secs = float(cfg.get("scene_secs", 11) or 11)
    except (TypeError, ValueError):
        secs = 11.0
    try:
        cap = int(cfg.get("max_scenes", 40))
    except (TypeError, ValueError):
        cap = 40
    try:
        m = float(minutes)
    except (TypeError, ValueError):
        return _int(cfg.get("scenes"), 15)
    if m <= 0 or secs <= 0:
        return _int(cfg.get("scenes"), 15)
    # عدد المشاهد من كلمات المشهد المطلوبة (words_per_scene) لو محددة، عشان
    # الكاتب ياخد نصيب أكبر في كل مشهد بدل مشاهد كتير فقيرة.
    try:
        per = int(cfg.get("words_per_scene", 24) or 0)
    except (TypeError, ValueError):
        per = 24
    try:
        wpm = float(cfg.get("voice_wpm", 100) or 100)
    except (TypeError, ValueError):
        wpm = 100.0
    if per > 0 and wpm > 0:
        # سقف للأعلى: مشهد أقل معناه فيديو أقصر من المطلوب
        return max(3, min(cap, int((m * wpm + per - 1) // per)))
    return max(3, min(cap, int(round(m * 60.0 / secs))))


def _min_fill(cfg):
    """أقل نسبة ملء مقبولة من الطول المطلوب (fact_check_min_fill)."""
    try:
        v = float(cfg.get("fact_check_min_fill", length.DEFAULT_MIN_FILL))
    except (TypeError, ValueError):
        v = length.DEFAULT_MIN_FILL
    return min(max(v, 0.0), 1.0)


def _script_retries(cfg):
    """كام مرة نعيد كتابة السكربت كامل لو طلع قصير (script_retries)."""
    try:
        n = int(cfg.get("script_retries", 1))
    except (TypeError, ValueError):
        n = 1
    return max(0, min(3, n))


# رفض الحارس الشرعي بيبدأ بالبادئة دي (autovideo/script/religious.py).
GUARD_REJECTION = "حارس الدقة الشرعية"


def _guard_retries(cfg):
    """كام مرة نولّد سكربت جديد لو الحارس الشرعي رفضه (script_guard_retries)."""
    try:
        n = int(cfg.get("script_guard_retries", 2))
    except (TypeError, ValueError):
        n = 2
    return max(0, min(3, n))


def _int(v, default):
    try:
        n = int(float(v))
        return n if n > 0 else default
    except (TypeError, ValueError):
        return default


def _write_custom(custom):
    """يكتب custom_settings.json ذرياً (نفس أسلوب الحفظ في المشروع)."""
    path = config.CUSTOM_FILE
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(custom, f, ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def _consume_redo(custom, why):
    c2 = dict(custom)
    c2.pop("redo_id", None)
    try:
        _write_custom(c2)
    except Exception as e:
        raise PermanentError(why + str(e))
    return c2


def _redo_job(rec, custom, state, save):
    """يبني مهمة إعادة إنتاج من سجل قديم: نفس المشاهد، من غير أي أثر رفع."""
    j = json.loads(json.dumps(rec["job"]))
    for sc in j["scenes"]:
        sc["image"] = sc["audio"] = sc["clip"] = False
    j["final"] = False
    j["uploaded"] = False
    j["history_pending"] = False
    j["redo_of"] = rec["id"]
    required = {
        "yt": bool(custom.get("upload_yt", True)),
        "fb": bool(custom.get("upload_facebook", False)),
        "tt": bool(custom.get("upload_tiktok", False)),
    }
    # الشكل القديم بيفضل yt/fb/tt، وig بيتضاف بس لما يكون مطلوب.
    if bool(custom.get("upload_instagram", False)):
        required["ig"] = True
    j["required_uploads"] = required
    j["save_local_required"] = bool(custom.get("save_local", True))
    j["hist_id"] = None
    j["video_id"] = None
    j["fb_video_id"] = None
    j["tiktok_done"] = False
    for key in ("ig_media_id", "ig_publish_uncertain", "ig_upload_uncertain",
                "drive_file_id", "drive_cleanup_pending", "ig_creation_id", "ig_caption"):
        j.pop(key, None)
    for flag in ("yt_upload_uncertain", "fb_upload_uncertain", "tiktok_upload_uncertain"):
        j.pop(flag, None)
    delivery_policy(j, custom)
    state["job"] = j
    save(state)
    return j


def new_job(state, save, custom=None, cfg=None, gemini_fn=None, wipe_fn=None,
            thumb_bg_fn=None, tashkeel_fn=None):
    """يجهّز state["job"] جديدة (أو إعادة إنتاج) ويحفظها.

    بيرمي PermanentError لو فيه مهمة سابقة غير مكتملة، عشان ما نضيعش شغل
    ولا ننشر حاجة مرتين.
    """
    cfg = config.CFG if cfg is None else cfg
    custom = config.custom() if custom is None else custom
    from autovideo.state import is_incomplete
    if is_incomplete(state.get("job")):
        raise PermanentError("هناك مهمة سابقة غير مكتملة؛ تم منع إنشاء مهمة جديدة حفاظًا على الملفات والحالة")

    current = state.get("job")
    topic = custom.get("topic")
    manual = isinstance(topic, str) and bool(topic.strip())
    rid = custom.get("redo_id")

    # استكمال طلب Redo قديم اتحفظ قبل ما يتنفذ
    if (rid and current and current.get("uploaded")
            and not current.get("history_pending")
            and str(current.get("redo_of")) == str(rid)):
        custom = _consume_redo(custom, "تعذر استكمال استعادة طلب Redo القديم: ")
        rid = None
        print("تم استهلاك طلب Redo سابق؛ منعنا تكراره.")

    if rid:
        rec = next((h for h in history.load() if str(h.get("id")) == str(rid)), None)
        if rec and rec.get("job") and rec["job"].get("scenes"):
            j = _redo_job(rec, custom, state, save)
            _consume_redo(custom, "تم حفظ مهمة Redo لكن تعذر تحديث الإعدادات: ")
            if wipe_fn:
                wipe_fn()
            if thumb_bg_fn:
                thumb_bg_fn(j.get("topic", ""))
            print("إعادة إنتاج فيديو من السجل:", j.get("title"))
            return j
        print("Redo id not found in history - making a new video")
        _consume_redo(custom, "تعذر تحديث إعداد إعادة الإنتاج: ")

    # المواضيع المحاولة (حتى الفاشلة) بتتحسب ضمن الممنوع تكراره
    used_list = history.recent_topics(60) + [str(x) for x in
                                             (state.get("attempted_topics") or [])]
    if manual:
        topic = topic.strip()
        head = "اكتب سيناريو فيديو وثائقي عن الموضوع المطلوب بأسلوب راوٍ مشوّق."
        fmt = "قصة سردية متسلسلة"
        scenes_count = _int(custom.get("scenes"), scenes_for(minutes(custom, cfg), cfg))
        words = _int(custom.get("words"),
                     _int(cfg.get("words"), _int(cfg.get("words_per_scene"), 60)))
        words = writer.words_for(minutes(custom, cfg), scenes_count, words, cfg=cfg)
    else:
        head = ("اختر موضوعا مثيرا وحقيقيا لفيديو معلومات وثائقي، موضوعا جديدا تماما.\n"
                "التشكيل لازم يطابق موقع الكلمة في الجملة: المبتدأ والخبر والفاعل مرفوع، "
                "والمفعول به منصوب، والمضاف إليه والمجرور بالكسرة. نفس الكلمة بتتغيّر "
                "حركتها بحسب موقعها (زي «مَشَقَّة» و«أَسْفَل»)، فممنوع تحط حركة ثابتة "
                "من غير ما تبص للجملة اللي فيها.")
        fmt = topics.pick_format(state)
        scenes_count = scenes_for(minutes(custom, cfg), cfg)
        words = writer.words_for(minutes(custom, cfg), scenes_count,
                                 _int(cfg.get("words"),
                                      _int(cfg.get("words_per_scene"), 60)), cfg=cfg)

    if manual:
        topic_line = ("الموضوع المطلوب: " + topic +
                      "\nاكتب في خانة topic في الرد الاسم ده نفسه زي ما هو، "
                      "من غير إعادة صياغة: بوابة المصدر بتدور على مقال ويكيبيديا "
                      "بنفس الاسم، والاسم المتغيّر بيوقف البناء.")
    else:
        area = topics.pick_area(state)
        # إشارة من بحث الناس: best-effort. لو الشبكة فشلت أو الإعداد مقفول،
        # السطر بيرجع زي ما كان بالظبط.
        hint = ""
        if str(cfg.get("topics_from_search", "1")).strip().lower() not in (
                "0", "false", "no", "off"):
            hint = suggest.hint(area, used_list)
        topic_line = ("المجال المقترح هذه المرة: " + area + "\n"
                      + (("مواضيع الناس بتدوّر عليها في المجال ده "
                          "(اختر واحدا منها أو موضوعا قريبا منه): " + hint + "\n")
                         if hint else "")
                      + "مواضيع سبق استخدامها (ممنوع تكرارها أو اختيار موضوع قريب منها): "
                      + ("، ".join(used_list[-60:]) or "لا يوجد"))

    def _repeat(t):
        return (not manual) and topics.is_repeat(t, used_list)

    requested = float(minutes(custom, cfg) or 0) * 60.0

    def _fill_secs(d):
        """قد إيه من الثواني الكلام الحالي يقدر يملاه بنفس السرعة والمشاهد."""
        return length.achievable_secs(
            [{"narration": s["narration"], "tts": s.get("tts", "")}
             for s in (d.get("scenes") or [])], cfg)

    def _write_script_from_models():
        """محاولة كتابة كاملة: توليد، فرض طول، تدقيق حقائق، تدقيق لغوي، تشكيل."""
        d = writer.generate(head, topic_line, scenes_count, words, fmt,
                            gemini_fn=gemini_fn, on_repeat=_repeat, cfg=cfg)
        # الموضوع بيتسجل هنا فورًا: لو التشغيل فشل بعد كده مايتكررش تاني
        topics.record_attempt(state, d.get("topic"))
        try:
            save(state)
        except Exception:
            pass
        print("Scenes: %d, ~%d words each" % (scenes_count, words), flush=True)

        # فرض طول السكربت قبل التدقيق: التعميق بعد التدقيق كان هيرجّع المعلومات
        # اللي التدقيق شالها.
        d = writer.enforce_length(d, minutes(custom, cfg), scenes_count, words,
                                  gemini_fn=gemini_fn, cfg=cfg)

        # الترتيب زي النسخة القديمة: مراجعة الحقائق، بعدها التدقيق اللغوي.
        # المراجعة الشرعية والوقائع بدور مستقل: موديل تاني بيفحص شغل الكاتب
        d = factcheck.fact_check(d, gemini_fn or writer.for_role("review", cfg), cfg=cfg)
        before_proof = json.loads(json.dumps(d.get("scenes") or []))
        d = writer.proofread(d, gemini_fn=gemini_fn, cfg=cfg)
        # التدقيق اللغوي بيغيّر النص بعد الحارس: المشهد المخالف يرجع لنصه القديم
        # (اللي عدّى الحارس خلاص)، والبناء بيكمل.
        religious.guard_edit({"scenes": before_proof}, d, cfg=cfg, where="Proofread")
        if tashkeel_fn is not None:
            before_tash = json.loads(json.dumps(d.get("scenes") or []))
            d = tashkeel_fn(d)
            # النسخة المشكّلة هي اللي بتتقرا بصوت، فبتتفحص كمان
            religious.guard_edit({"scenes": before_tash}, d, cfg=cfg, where="Tashkeel")
        return d

    def _write_script():
        """محاولة كتابة كاملة، وبعد فشل كل الموديلات: سكربت جاهز من ملف ثابت.

        الموديل الأول زي ما هو. الملف الثابت (scripts/pending_script.json)
        مايتقريش غير لما الموديلات كلها ترمي QuotaStop، ولو مش موجود أو مش
        على الشكل الخطأ بيطلع زي الأول والتشغيل بيوقف.
        """
        nonlocal requested
        try:
            return _write_script_from_models()
        except QuotaStop:
            d = pending.load(cfg=cfg, log=lambda m: print(m, flush=True))
            if d is None:
                raise
            print("PENDING SCRIPT: all models are out of quota - continuing with the "
                  "ready script, no model calls from here", flush=True)
            # السكربت الجاهز مكتوب ومخلص: مفيش توسيع ولا تدقيق ولا تشكيل، عشان
            # التشغيل مايقعش تاني على نفس الكوتة اللي خلصت.
            ach = length.achievable_secs(
                [{"narration": s.get("narration", ""), "tts": s.get("tts", "")}
                 for s in (d.get("scenes") or [])], cfg)
            if requested > 0 and ach > 0 and ach < requested:
                print("PENDING SCRIPT: the ready script fills %.0fs of the %.0fs "
                      "requested - building it at its own length"
                      % (ach, requested), flush=True)
                requested = float(round(ach))
            # سكربت جاهز ومكتوب بإيد حد: مفيش تدقيق حقائق ولا لغوي عليه
            # السبب نص مش True: السجل كان بيقول «فحص الحقائق اتخطى: True» ومايقولش ليه.
            d["fact_check_skipped"] = ("all models are out of quota - the ready script "
                                       "was used without fact-check")
            topics.record_attempt(state, d.get("topic"))
            try:
                save(state)
            except Exception:
                pass
            return d

    # إنتاج الكاتب بيتفاوت كتير من تشغيل لتشغيل (409 كلمة مرة، 245 مرة)،
    # فكتابة واحدة سيئة كانت بتوقف البناء كله عند بوابة الحد الأدنى. بنعيد
    # كتابة السكربت كامل من الأول - مش توسيع، التوسيع هو اللي بيشبع - وبنمسك
    # الأحسن بنسبة الملء. لو المحاولتين قصيرين، البناء بيوقف زي ما كان.
    # رفض الحارس الشرعي مش خطأ في الكود: السكربت نفسه هو اللي وحش (نسبة أو
    # حكم بلا مصادر). بنولّد سكربت جديد بدل الرمي من أول محاولة، ولو كل
    # المحاولات اترفضت بنسجل السبب الحرفي في الحالة قبل الرمي.
    rejected = []
    data = None
    for guard_try in range(0, _guard_retries(cfg) + 1):
        try:
            data = _write_script()
            break
        except PermanentError as e:
            if GUARD_REJECTION not in str(e):
                raise
            rejected.append(str(e)[:300])
            print("SCRIPT REJECTED by the religious guard (try %d/%d): %s"
                  % (guard_try + 1, _guard_retries(cfg) + 1, str(e)[:300]),
                  flush=True)
    if data is None:
        try:
            state["script_rejected"] = {
                "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                "reason": rejected[-1], "attempts": len(rejected)}
            save(state)
        except Exception as e:
            print("SCRIPT REJECTED: could not record the reason (%r)" % (e,),
                  flush=True)
        raise PermanentError(rejected[-1])
    fill = _fill_secs(data)
    for attempt in range(1, _script_retries(cfg) + 1):
        if requested <= 0 or fill >= requested * _min_fill(cfg):
            break
        print("SCRIPT RETRY %d: %d words fill %.0fs of %.0f (%.0f%%) - writing again"
              % (attempt, writer.count_words(data), fill, requested,
                 (fill / requested * 100) if requested else 0), flush=True)
        try:
            again = _write_script()
        except (QuotaStop, PermanentError):
            raise
        except Exception as e:
            print("SCRIPT RETRY %d failed (%r) - keeping the first script"
                  % (attempt, e), flush=True)
            break
        fill2 = _fill_secs(again)
        keep_retry = fill2 > fill
        print("SCRIPT RETRY %d: %d words fill %.0fs of %.0f (%.0f%%) - keeping the %s"
              % (attempt, writer.count_words(again), fill2, requested,
                 (fill2 / requested * 100) if requested else 0,
                 "retry" if keep_retry else "first attempt"), flush=True)
        if keep_retry:
            data, fill = again, fill2
        else:
            # إعادة كتابة كاملة من غير تحسّن = نداء موديل زيادة على الفاضي
            print("SCRIPT RETRY %d: no improvement - stopping here" % attempt,
                  flush=True)
            break

    # هدف الطول: لو التدقيق قلّل النص، بنحسب هدف من الكلام اللي فضل بدل ما
    # نمدّه بتفاصيل جديدة، وبنقف لو اللي فضل مش قادر يملأ الطول المطلوب.
    target = length.fit_target(
        [{"narration": s["narration"], "tts": s.get("tts", "")} for s in data["scenes"]],
        requested, cfg, shrink=float(data.get("fact_check_shrink") or 0.0))

    scenes = [{"narration": s["narration"], "tts": s.get("tts", ""),
               "image_prompt": s["image_prompt"], "search_query": s.get("search_query", ""),
               "image": False, "audio": False, "clip": False} for s in data["scenes"]]
    st_job = {
        "topic": data["topic"],
        "topic_en": (re.search(r"\(([^)]+)\)", data["topic"]) or [None, ""])[1],
        "title": data["title"],
        "thumb_text": data.get("thumb_text", ""),
        # ستايل واحد لكل الصور بدل اختيار عشوائي لكل فيديو: العشوائية كانت
        # بتخلي كل فيديو بمزاج مختلف، وده اللي كان بيبان «مولّد».
        "sources": data.get("sources", []), "style": image_style(None, cfg),
        "description": data.get("description", ""), "tags": data.get("tags", []),
        "hashtags": data.get("hashtags", []),
        "chapters": [x.get("chapter", "") for x in data["scenes"]],
        "scenes": scenes, "final": False, "uploaded": False,
        # الهدف بالثواني: بيستخدمه فرض الطول والتحقق من المدة النهائية
        "target_secs": target,
        "requested_secs": requested,
        "fact_check_shrink": float(data.get("fact_check_shrink") or 0.0),
        # فيديو اتنشر من غير تدقيق حقائق: علامة واضحة في الحالة والسجل
        "fact_check_skipped": bool(data.get("fact_check_skipped")),
        "required_uploads": {
            "yt": bool(custom.get("upload_yt", True)),
            "fb": bool(custom.get("upload_facebook", False)),
            "tt": bool(custom.get("upload_tiktok", False)),
            "ig": bool(custom.get("upload_instagram", False)),
        },
        "save_local_required": bool(custom.get("save_local", True)),
        "history_pending": False, "thumb_done": False, "quote_done": False}
    state["job"] = st_job
    save(state)
    if wipe_fn:
        wipe_fn()
    if thumb_bg_fn:
        thumb_bg_fn(data["topic"])
    return st_job
