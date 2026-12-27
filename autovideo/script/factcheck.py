"""مراجعة الحقائق: تدقيق مباشر، ثم مقارنة بمراجع ويكيبيديا.

المراجعة بتحافظ على عدد المشاهد وطولها، وبترفض أي رد مش على الشكل، وبترجع
النص زي ما هو لو حصل خطأ. أي معلومة مش متأكد منها بتتلطّف أو بتتشال.
"""
import json
import re

import requests

from autovideo import config, errors
from autovideo.errors import PermanentError, QuotaStop
from autovideo.script import religious


def _strict(cfg):
    """الفشل بيوقف البناء افتراضيًا: سكربت من غير تدقيق مايتنشرش."""
    return bool(cfg.get("fact_check_strict", True))


def _retries(cfg):
    """عدد إعادات المحاولة لو رد المدقق شكله غلط (fact_check_retries، افتراضي 2)."""
    try:
        n = int(cfg.get("fact_check_retries", DEFAULT_RETRIES))
    except (TypeError, ValueError):
        n = DEFAULT_RETRIES
    return max(0, min(n, 5))


def _model():
    """آخر موديل اشتغل، للوج (استيراد جوّه الدالة عشان مايبقاش دائري)."""
    try:
        from autovideo.script import writer as _writer
        return _writer.last_model() or "unknown"
    except Exception:
        return "unknown"


def _scenes_problem(res, want):
    """شكل رد المدقق: نص المشاهد ناقص = نداء فاشل، مش نتيجة."""
    if not isinstance(res, dict):
        return "top level is %s, not an object" % type(res).__name__
    sc = res.get("scenes")
    if not isinstance(sc, list):
        return "scenes is %s, not a list" % type(sc).__name__
    if len(sc) != want:
        return "%d of %d scenes returned" % (len(sc), want)
    bad = [i for i, x in enumerate(sc)
           if not isinstance(x, dict) or not str(x.get("narration") or "").strip()]
    if bad:
        return "scene %s has no narration text" % ", ".join(str(i + 1) for i in bad[:4])
    return ""


def _claims_problem(res, floor=0, words=0):
    """شكل قايمة الادعاءات: غلطها مايوقفش البناء، بس يستاهل محاولة تانية.

    floor: أقل عدد ادعاءات مقبول للنص ده. رد فيه ادعاء واحد على 300 كلمة
    معناه إن التدقيق ماشتغلش فعلًا - مرور ساكت مش توثيق.
    """
    cl = res.get("claims")
    # الحد بيتطبق بس لما الرد يرد على سؤال الادعاءات بقايمة مقروءة. رد من غير
    # قايمة خالص مش "مرور ساكت" بالمعنى ده - ليه مساره القديم (سطر "no claims").
    if floor and isinstance(cl, list):
        got = len([c for c in cl if isinstance(c, dict)])
        if got < floor:
            return ("%d claim(s) for %d words (floor %d) - the audit did not "
                    "really run" % (got, words, floor))
    if cl is None:
        return ""
    if not isinstance(cl, list):
        return "claims is %s, not a list" % type(cl).__name__
    bad = [i for i, c in enumerate(cl) if not isinstance(c, dict)]
    if bad:
        return "claim %s is not an object" % ", ".join(str(i + 1) for i in bad[:3])
    return ""


def _run_attempts(name, cfg, call, check, log=print, soft_check=None):
    """(res, why): بيعيد النداء لو الشكل غلط، وبيرجع None لو كل المحاولات فشلت.

    soft_check (الادعاءات) مايلغيش الرد: لو المشاهد سليمة بترجع مع سبب ناعم.
    """
    attempts = _retries(cfg) + 1
    why, usable = "", None
    for attempt in range(1, attempts + 1):
        try:
            res = call()
        except QuotaStop:
            # الكوتة خلصت: مفيش إعادة ولا محاولة تانية، بنكمل بالنص اللي دخل المدقق.
            errors.note_quota()
            why = "Gemini quota exhausted (429)"
            log("QUOTA: %s skipped, continuing with the unchecked text" % name, flush=True)
            return None, why
        except PermanentError:
            raise
        except Exception as e:
            why = "call failed: %r" % (e,)
        else:
            why = check(res) or ""
            if not why:
                soft = soft_check(res) if soft_check else ""
                if not soft:
                    return res, ""
                usable = usable if usable is not None else res
                why = soft
        log("%s attempt %d (%s): %s - retrying"
            % (name, attempt, _model(), why), flush=True)
    return usable, why


def _skipped(name, why, cfg, data, log=print):
    """مفيش رد صالح: بنكمل بالنص اللي دخل المدقق، والسطر ده مايتوهش."""
    msg = ("FACTCHECK SKIPPED: no usable response after %d attempts (%s): %s - "
           "continuing with the unchecked text"
           % (_retries(cfg) + 1, _model(), why))
    log(msg, flush=True)
    try:
        data["fact_check_skipped"] = msg
    except Exception:
        pass


def _fail(cfg, what, err, log=print):
    msg = "التدقيق فشل (%s): %s" % (what, str(err)[:200])
    if _strict(cfg):
        raise PermanentError(msg + " - البناء وقف بدل ما ينشر سكربت من غير مراجعة")
    log(msg + " - بنكمل (fact_check_strict=false)")

UA = {"User-Agent": "autovideo/1.0 (personal documentary project)"}


class LookupUnavailable(Exception):
    """كل محاولات البحث فشلت (شبكة أو سيرفر) - ده مش دليل إن الموضوع مالوش مقال."""

DEFAULT_RETRIES = 2      # محاولات إضافية لو رد المدقق شكله غلط


STOP_WORDS = {"بنت", "ابن", "بن", "ابو", "أبو", "the", "of", "and", "in", "on", "a", "an"}
MIN_EXTRACT = 40        # نص قصير صح أحسن من مقال طويل غلط


def _norm(word):
    """نشيل حرف الجر الملزوق: «لصفية» تبقى «صفية» عشان تطابق عنوان المقال."""
    w = str(word or "").strip("«»\"'()[]،,.:;!?")
    if len(w) > 3 and w[0] in "لبكوف" and w[1:].strip():
        return w[1:]
    return w


def _phrase_words(phrase):
    """كلمات البحث للاستعلام، مش محلل النص الكامل بتاع fact_check2."""
    return [x for x in (_norm(w) for w in re.split(r"[\s،,()]+", str(phrase or ""))) if len(x) > 2]


def _queries(phrase):
    """جملة الموضوع كاملة، وبعدها ذيولها: العنوان الحقيقي غالباً في الآخر."""
    words = str(phrase or "").split()
    out, seen = [], set()
    # موضوع من كلمة واحدة (زي «الأهرامات») لازم يتسأل بيه كامل، وإلا مفيش
    # أي استعلام خالص ويبقى الحارس أعمى عن موضوعات كتير.
    for n in ((len(words), 4, 3, 2) if len(words) > 1 else (1,)):
        if n < 1 or n > len(words):
            continue
        q = " ".join(words[-n:]) if n < len(words) else " ".join(words)
        q = q.strip()
        if q and q not in seen:
            seen.add(q)
            out.append(q)
    return out


def _bare(w):
    """نشيل «ال» التعريف: «الأهرامات» لازم تطابق عنوان «أهرامات الجيزة»."""
    w = str(w or "")
    return w[2:] if w.startswith("ال") and len(w) > 4 else w


def _title_matches(title, words):
    """عنوان المقال فيه كلمة مميزة من الموضوع (مش كلمة زي «بنت»)."""
    t = str(title or "")
    bare = _bare(t)
    for w in words:
        if w.lower() in STOP_WORDS:
            continue
        if w and (w in t or _bare(w) in bare):
            return True
    return False


def _wiki_search(lang, q, http, log):
    try:
        r = http.get("https://%s.wikipedia.org/w/api.php" % lang, params={
            "action": "query", "format": "json", "generator": "search",
            "gsrsearch": q, "gsrlimit": 2,
            "prop": "extracts|info", "exintro": 1, "explaintext": 1,
            "exchars": 1100, "inprop": "url", "redirects": 1},
            headers=UA, timeout=30)
        r.raise_for_status()
        return sorted((r.json().get("query") or {}).get("pages", {}).values(),
                      key=lambda x: x.get("index", 99))
    except Exception as e:
        log("Wikipedia lookup skipped (%s, %r): %s" % (lang, q, type(e).__name__))
        return None


def wiki_context(topic, http=requests, log=print):
    """أول 3 مقالات ويكيبيديا عن الموضوع نفسه، أو قايمة فاضية.

    بنسأل بعنوان المقال مش بجملة الموضوع كاملة: «الرحى اليدوية لصفية بنت حيي»
    رجّعت مقال مكة والطائف، والمدقق بياخد النص ده على إنه دليل. وبنقبل نص
    قصير لو العنوان مطابق - 76 حرف صح أحسن من 1200 حرف عن موضوع تاني.
    """
    raw = str(topic or "")
    m = re.search(r"\(([^)]+)\)", raw)
    en = m.group(1).strip() if m else ""
    ar = re.sub(r"\([^)]*\)", " ", raw).strip()
    out = []
    checked = 0
    for lang, phrase in (("ar", ar), ("en", en or ar)):
        if not phrase:
            continue
        words = _phrase_words(phrase)
        for q in _queries(phrase):
            pages = _wiki_search(lang, q, http, log)
            if pages is None:
                continue
            checked += 1
            log("WIKI: %s search %r -> %s" % (lang, q, [p.get("title") for p in pages]))
            for pg in pages:
                title = str(pg.get("title") or "")
                if words and not _title_matches(title, words):
                    log("WIKI: %s %r -> %r skipped (title does not match the topic)" % (lang, q, title))
                    continue
                txt = (pg.get("extract") or "").strip()
                if len(txt) < MIN_EXTRACT:
                    log("WIKI: %s %r -> %r skipped (extract too short: %d)" % (lang, q, title, len(txt)))
                    continue
                out.append({"title": title, "url": pg.get("fullurl", ""),
                            "text": txt, "query": q})
                break
            if out:
                break
    if not checked:
        raise LookupUnavailable("مفيش أي بحث ويكيبيديا نجح للموضوع %r" % raw[:80])
    return out[:3]


def _topic_strict(cfg):
    """البوابة الصارمة اختيارية (topic_guard_strict، مقفولة افتراضيًا)."""
    try:
        return bool((cfg or {}).get("topic_guard_strict", False))
    except Exception:
        return False


def topic_guard(topic, cfg=None, http=requests, log=print):
    """موضوع مالوش مقال ويكيبيديا مطابق مايتبنيش أصلاً.

    البوابة دي بتوقف التشغيل قبل أي رندر، وبتقول بحثت عن إيه وجاب إيه - لأن
    الموضوع اللي مالوش مصدر بيطلع فيديو كل ادعاءاته «low» في التدقيق، وده
    فشل بيتكرر كل يوم من غير ما حد يعرف السبب.
    """
    seen = []

    def _log(msg):
        seen.append(str(msg))
        log(msg)

    try:
        refs = wiki_context(topic, http=http, log=_log)
    except LookupUnavailable:
        _log("TOPIC GUARD: skipped - ويكيبيديا مش متاحة دلوقتي فما قدرناش نتحقق "
             "من الموضوع %r (%s). البناء بيكمل، والنشر لسه موقوف على مراجعة حقيقية"
             % (str(topic)[:80], " | ".join(seen[-2:]) or "مفيش بحث اتقال"))
        return []
    if not refs:
        # قرار صاحب المشروع: موضوع من غير مقال مطابق مايوقفش البناء. فيديو
        # أقل جودة بينشر أحسن من يوم فاضي، والتحذير بيفضل في اللوج عشان
        # الموضوعات اللي بتفشل تتعرف وتتصحح من المصدر.
        msg = ("TOPIC GUARD: warning - مفيش مقال ويكيبيديا مطابق للموضوع %r. "
               "البناء بيكمل بتحذير (الموضوع غير موثّق). البحث: %s"
               % (str(topic)[:120], " | ".join(seen[-4:]) or "مفيش"))
        if _topic_strict(cfg):
            raise PermanentError(msg)
        _log(msg)
        return []
    print("TOPIC GUARD: ok - %s" % " / ".join(r["title"] for r in refs), flush=True)
    return refs


def fact_check_v1(data, gemini_fn, cfg=None, stats=None, orig=None):
    """تدقيق مباشر: يصحح الغلط ويحذف أو يعمّم غير المؤكد."""
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("fact_check", True):
        return data
    try:
        inp = json.dumps({
            "title": data["title"],
            "description": data.get("description", ""),
            "scenes": [{"narration": x["narration"]} for x in data["scenes"]]},
            ensure_ascii=False)
        prompt = (
            "أنت مدقق حقائق صارم لفيديوهات معلومات وثائقية. راجع النص التالي: "
            "صحّح أي معلومة خاطئة، وأي رقم أو تاريخ أو اسم غير مؤكد احذفه أو صغه بشكل عام "
            "(مثل: قبل آلاف السنين، نحو، يقدّر العلماء)، ولا تخترع معلومات جديدة. "
            "حافظ على نفس الأسلوب وعدد المشاهد، وعلى السؤال في أول مشهد "
            "والسؤال والجملة الختامية في آخر مشهد. "
            "الطول مهم: كل مشهد يفضل بنفس عدد كلماته تقريبا، وماينفعش تقصّره بأكثر "
            "من 10%. المشهد اللي مافيهوش معلومة غلط سيبه زي ما هو بالحرف. "
            "أعد JSON فقط بهذا الشكل: "
            '{"title": "...", "description": "...", "scenes": [{"narration": "..."}], '
            '"changes": [{"scene": 0, "note": "وصف مختصر", '
            '"kind": "removed|corrected|softened|reworded"}]}\n'
            "في changes حط لكل تعديل رقم المشهد (scene، يبدأ من 0)، ووصف مختصر (note)، "
            "ونوعه (kind): removed لو شلت معلومة، corrected لو صحّحت معلومة، softened "
            "لو عمّمتها، reworded لو الفرق صياغة بس من غير أي تغيير في المعلومات.\n\n"
            + inp)
        res, why = _run_attempts("fact_check", cfg, lambda: gemini_fn(prompt),
                                 lambda r: _scenes_problem(r, len(data["scenes"])), print)
        if res is None:
            _skipped("fact_check", why, cfg, data, print)
            return data
        sc = res["scenes"]
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if res.get("title"):
            data["title"] = res["title"]
        if res.get("description"):
            data["description"] = res["description"]
        ch = res.get("changes", []) or []
        print("Fact-check: %d change(s)" % len(ch))
        for c in ch[:8]:
            if isinstance(c, dict):
                print(" - scene %s: %s" % (c.get("scene", "?"), str(c.get("note", ""))[:110]))
            else:
                print(" -", str(c)[:120])
        _collect_edits(stats, ch, orig or [])
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        _fail(cfg, "fact_check_v1", e)
    return data


def fact_check2(data, gemini_fn, cfg=None, http=requests, stats=None, orig=None):
    """مراجعة متشككة مقابل ويكيبيديا، مع تسجيل المراجع في data["sources"]."""
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("fact_check2", True):
        return data
    try:
        orig = [x["narration"] for x in data["scenes"]]
        inp = json.dumps({"scenes": [{"narration": t} for t in orig]}, ensure_ascii=False)
        try:
            refs = wiki_context(data.get("topic", ""), http) if cfg.get("wiki_check", True) else []
        except LookupUnavailable:
            refs = []
        ref_txt = ""
        if refs:
            ref_txt = ("\nمراجع مستقلة للمقارنة (من ويكيبيديا). إذا تعارض رقم أو تاريخ "
                       "أو اسم في النص مع المرجع فصحّحه حسب المرجع أو عمّمه، "
                       "وما لا يظهر في المرجع ولا تتأكد منه فاجعله تحفظيا. "
                       "لا تضف معلومات جديدة من المرجع إلا للتصحيح:\n"
                       + "\n---\n".join(r["title"] + ": " + r["text"] for r in refs) + "\n\n")
            print("Fact-check2: %d wikipedia reference(s)" % len(refs))
        else:
            print("Fact-check2: no independent reference found")
        prompt = (
            "أنت مراجع حقائق متشكك لفيديو وثائقي. " + ref_txt +
            "1) استخرج أخطر المعلومات المحددة في النص (أرقام، تواريخ، أسماء، "
            "أسباب مؤكدة، مقارنات، أرقام قياسية). "
            "2) قيّم ثقتك في كل معلومة: high أو medium أو low. "
            "3) أعد كتابة كل مشهد بحيث تبقى معلومات high كما هي، وتُصاغ medium "
            "بصيغة تقريبية أو تحفظية (يُعتقد، نحو، حسب روايات)، وتُحذف معلومات low "
            "أو تُعمّم، دون اختراع أي معلومة جديدة. "
            "حافظ على نفس عدد المشاهد والأسلوب "
            "والسؤال في أول مشهد والجملة الختامية في آخر مشهد. "
            "الطول مهم: كل مشهد يفضل بنفس عدد كلماته تقريبا، وماينفعش تقصّره بأكثر "
            "من 10% إلا لو شلت منه معلومة low فعلًا. المشهد اللي مافيهوش معلومة "
            "low سيبه زي ما هو بالحرف. "
            'أعد JSON فقط بهذا الشكل: {"scenes": [{"narration": "..."}], '
            '"claims": [{"claim": "...", "confidence": "high|medium|low", '
            '"action": "kept|softened|removed", "scene": 0}]}\n'
            "وفي كل claim حط رقم المشهد (scene، يبدأ من 0) اللي الادعاء ده فيه.\n\n"
            + inp)
        words_in = sum(len(str(t).split()) for t in orig)
        floor_in = _claims_floor(cfg, words_in)
        res, why = _run_attempts(
            "fact_check2", cfg, lambda: gemini_fn(prompt),
            lambda r: _scenes_problem(r, len(orig)), print,
            soft_check=lambda r: _claims_problem(r, floor_in, words_in))
        provider = "primary"
        if not _real_audit(res, floor_in, len(orig)):
            # الرد الأول مش تدقيق حقيقي: بنكمل السلسلة بالترتيب، مزوّد ورا
            # مزوّد، وكل واحد بياخد سطره في اللوج بنتيجته - عشان الفشل يتشخّص
            # من اللوج لوحده. أول تدقيق حقيقي بيوقف السلسلة، ولو كلهم فشلوا
            # بنقولها صريحة بدل ما نعدّي مرور ساكن على إنه تدقيق.
            print("REVIEW: primary gave no real audit (%s) - next provider"
                  % (why or ("%d claim(s) for %d words"
                             % (_claim_count(res), words_in))), flush=True)
            chain = _review_backups(cfg)
            # الحد الأدنى بيتبعت للمزوّدين عشان مخطط الرد يقدر يفرضه (minItems).
            chain_cfg = dict(cfg)
            chain_cfg["review_floor"] = floor_in
            for name, call in chain:
                try:
                    alt = call(prompt, cfg=chain_cfg, log=print)
                except (QuotaStop, PermanentError):
                    raise
                except Exception as e:
                    print("REVIEW: %s failed (%s: %s) - next provider"
                          % (name, type(e).__name__, str(e)[:120]), flush=True)
                    continue
                if alt is None:
                    print("REVIEW: %s gave nothing usable - next provider" % name,
                          flush=True)
                    continue
                if _real_audit(alt, floor_in, len(orig)):
                    print("REVIEW: %s answered with a real audit (%d claim(s) for "
                          "%d words) - chain stops here"
                          % (name, _claim_count(alt), words_in), flush=True)
                    res, why, provider = alt, "", name
                    break
                print("REVIEW: %s reply is not a real audit (%d claim(s) for %d "
                      "words, floor %d) - next provider"
                      % (name, _claim_count(alt), words_in, floor_in), flush=True)
            else:
                print("REVIEW: no provider returned a usable audit (tried: primary%s)"
                      % "".join(", " + n for n, _ in chain), flush=True)
                provider = ""
                # مسار تالت من غير أي موديل: مطابقة الادعاءات بمراجع ويكيبيديا.
                local, lwhy = local_audit(data, cfg, http, print)
                if local and _real_audit(local, floor_in, len(orig)):
                    print("REVIEW: local wikipedia audit passed (%d claim(s) for "
                          "%d words) - no model needed"
                          % (_claim_count(local), words_in), flush=True)
                    res, why, provider = local, "", "local-wiki"
                else:
                    print("REVIEW: local wikipedia audit refused (%s)"
                          % str(lwhy)[:200], flush=True)
        if res is None:
            _skipped("fact_check2", why, cfg, data, print)
            return data
        if provider:
            print("REVIEW: %d claim(s) for %d words - answered by %s (%s)"
                  % (_claim_count(res), words_in,
                     _model() if provider == "primary" else provider, provider),
                  flush=True)
        claims_out = res.get("claims")
        if floor_in and isinstance(claims_out, list):
            got = len([c for c in claims_out if isinstance(c, dict)])
            if got < floor_in:
                # مرور ساكت مش توثيق: النص بيرجع زي ما دخل، والبناء بيمنع النشر.
                _skipped("fact_check2",
                         "%d claim(s) for %d words (floor %d) - the audit did "
                         "not really run" % (got, words_in, floor_in),
                         cfg, data, print)
                return data
        if why:
            print("FACTCHECK: claims unreadable after %d attempts (%s): %s - "
                  "treating as no claims" % (_retries(cfg) + 1, _model(), why),
                  flush=True)
        sc = res["scenes"]
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if refs:
            data["sources"] = [{"title": r["title"], "url": r["url"]}
                               for r in refs if r["url"]]
        cl = res.get("claims")
        cl = [c for c in cl if isinstance(c, dict)] if isinstance(cl, list) else []
        _collect_edits(stats, cl, orig or [])
        low = [c for c in cl if str(c.get("confidence", "")).lower() == "low"]
        print("Fact-check2: %d claims, %d low" % (len(cl), len(low)))
        for c in cl[:10]:
            print(" -", str(c.get("confidence")), str(c.get("action")),
                  str(c.get("claim"))[:90])
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        _fail(cfg, "fact_check2", e)
    return data


DEFAULT_MAX_SHRINK = 0.30      # أقصى نسبة كلام تتفقد في التدقيق قبل ما البناء يقف
DEFAULT_MIN_FILL = 0.80        # أقل نسبة من الطول المطلوب لازم النص يقدر يملاه
DEFAULT_SCENE_MAX_SHRINK = 0.10   # أقصى قص لمشهد من غير ما يتشال منه ادعاء
DEFAULT_MIN_CLAIMS_PER_100 = 3    # أقل ادعاءات لكل 100 كلمة عشان التدقيق يتحسب


def _claims_floor(cfg, words):
    """أقل عدد ادعاءات مقبول لعدد كلمات معين (0 = الباب مفتوح)."""
    try:
        per100 = float(cfg.get("fact_check_min_claims_per_100",
                               DEFAULT_MIN_CLAIMS_PER_100))
    except (TypeError, ValueError):
        per100 = DEFAULT_MIN_CLAIMS_PER_100
    if per100 <= 0 or words <= 0:
        return 0
    return max(1, int(round(words * per100 / 100.0)))


def _claim_count(res):
    """عدد الادعاءات المقروءة في الرد (0 لو مفيش قايمة)."""
    cl = (res or {}).get("claims")
    return len([c for c in cl if isinstance(c, dict)]) if isinstance(cl, list) else 0


def _real_audit(res, floor, want=0):
    """الرد ده توثيق حقيقي؟ مشاهد سليمة + قايمة ادعاءات فوق الحد."""
    if not isinstance(res, dict) or not isinstance(res.get("scenes"), list):
        return False
    sc = res["scenes"]
    if want and len(sc) != want:
        return False
    if any(not isinstance(x, dict) or not str(x.get("narration") or "").strip()
           for x in sc):
        return False
    if not isinstance(res.get("claims"), list):
        return False
    return not (floor and _claim_count(res) < floor)


def _review_backups(cfg=None):
    """سلسلة مزوّدي المراجعة البديلين بالترتيب، أو [] لو مش متاحين.

    السلسلة كلها: المزوّد الأول (Gemini/OpenRouter) - Cloudflare - Groq.
    الاستيراد جوّه الدالة عشان مايبقاش دائري.
    """
    try:
        from autovideo.script import providers
        chain = providers.review_backups(cfg)
    except Exception:
        return []
    out = []
    for item in chain or []:
        try:
            name, fn = item
        except (TypeError, ValueError):
            continue
        if callable(fn):
            out.append((str(name), fn))
    return out


def _words(data):
    return sum(len(str(s.get("narration") or "").split())
               for s in (data or {}).get("scenes") or [])


def _share(cfg, key, default):
    try:
        v = float(cfg.get(key, default))
    except (TypeError, ValueError):
        return default
    return v if 0 < v <= 1 else default


# كلمات بتقول إن التدقيق عدّل معلومة فعلًا (شالها أو صحّحها)، مش إنه أعاد صياغتها
EDIT_WORDS = ("حذف", "شال", "أزال", "إزالة", "ألغى", "استبعد", "صحّح", "تصحيح",
              "غلط", "خطأ", "removed", "deleted", "dropped", "corrected", "fixed")

# أنواع التعديل اللي بتحفظ النص الجديد: تغيير في المعلومة نفسها
EDIT_KINDS = ("removed", "corrected", "softened")


def _scene_of(item, orig):
    """رقم المشهد اللي التعديل بتاعه: من الرد نفسه، وإلا من نص الادعاء."""
    try:
        i = int(item.get("scene"))
    except (TypeError, ValueError):
        i = None
    if i is not None and 0 <= i < len(orig):
        return i
    claim = str(item.get("claim") or item.get("note") or "").strip()
    if len(claim) >= 8:
        for j, text in enumerate(orig):
            if claim in text or claim[:40] in text:
                return j
    return None


def _edit_kind(it):
    """نوع التعديل، أو None لو المدقق ما غيّرش معلومة (إعادة صياغة أو kept)."""
    if isinstance(it, str):
        note = it.lower()
        return "removed" if any(w in note for w in EDIT_WORDS) else None
    if not isinstance(it, dict):
        return None
    kind = str(it.get("kind") or it.get("action") or "").strip().lower()
    if kind in EDIT_KINDS:
        return kind
    if it.get("removed") is True:
        return "removed"
    note = str(it.get("note") or "").lower()
    if any(w in note for w in EDIT_WORDS):
        return "removed"
    return None


def _edits_by_scene(items, orig):
    """({رقم المشهد: {نوع: عدد}}, عدد الملاحظات اللي من غير رقم مشهد)."""
    by_scene, unattributed = {}, 0
    for it in items or []:
        kind = _edit_kind(it)
        if kind is None:
            continue
        i = _scene_of(it if isinstance(it, dict) else {"note": it}, orig)
        if i is None:
            unattributed += 1
            continue
        counts = by_scene.setdefault(i, {})
        counts[kind] = counts.get(kind, 0) + 1
    return by_scene, unattributed


def _collect_edits(stats, items, orig):
    """يجمّع تعديلات كل مرحلة في stats مشترك."""
    if stats is None:
        return
    by_scene, unattributed = _edits_by_scene(items, orig)
    for i, counts in by_scene.items():
        mine = stats["by_scene"].setdefault(i, {})
        for kind, n in counts.items():
            mine[kind] = mine.get(kind, 0) + n
    stats["unattributed"] += unattributed


def keep_edited_only(data, orig, stats, cfg=None, log=print):
    """التدقيق بيغيّر مشهد بس لما يكون عدّل فيه معلومة فعلًا.

    المشهد اللي رجع أقصر (أو أطول) من غير ما التدقيق يشيل أو يصحّح فيه حاجة،
    ده ضغط أسلوبي مش تصحيح، فبنرجّع نصه الأصلي. القياس على النص الأصلي قبل
    المرحلتين، عشان ضغط v1 ما يفضلش مستخبي تحت v2.
    """
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("fact_check_keep_length", True):
        return data
    scenes = data.get("scenes") or []
    if not scenes or not orig or len(scenes) != len(orig):
        return data
    if (stats or {}).get("unattributed"):
        log("FACTCHECK: %d edit note(s) without a scene number - keeping the "
            "rewritten text as is" % stats["unattributed"])
        return data
    by_scene = (stats or {}).get("by_scene") or {}
    for i, sc in enumerate(scenes):
        old = str(orig[i] or "")
        new = str(sc.get("narration") or "")
        if not old or not new:
            continue
        counts = by_scene.get(i) or {}
        total = sum(counts.values())
        if total and new != old:
            old_words, new_words = len(old.split()), len(new.split())
            diff = new_words - old_words
            removed = counts.get("removed", 0)
            # مشهد اتقص كتير من غير ما يتشال منه ادعاء: ده ضغط أسلوبي، مش
            # تدقيق. بنرجّع الأصل - التدقيق مابيغيّرش غير اللي عدّله.
            scene_limit = _share(cfg, "fact_check_scene_max_shrink",
                                 DEFAULT_SCENE_MAX_SHRINK)
            cut = ((old_words - new_words) / float(old_words)) if old_words else 0.0
            if not removed and cut > scene_limit:
                sc["narration"] = old
                log("FACTCHECK scene %d: rewrite rejected (%d%% shorter, no claim "
                    "removed) - kept as written" % (i + 1, round(cut * 100)))
                continue
            if removed == total:
                what = "%d claim%s removed" % (removed, "" if removed == 1 else "s")
            elif removed:
                what = "%d claims changed (%d removed)" % (total, removed)
            else:
                what = "%d claim%s changed" % (total, "" if total == 1 else "s")
            log("FACTCHECK scene %d: rewritten, %s by %d words, %s"
                % (i + 1, "shorter" if diff < 0 else ("longer" if diff > 0 else "same"),
                   abs(diff), what))
        else:
            sc["narration"] = old
            log("FACTCHECK scene %d: kept as written" % (i + 1))
    return data


def shrink_guard(data, before, cfg=None):
    """يفحص كمية الكلام اللي التدقيق شالها: نسبة، مش كل نقص.

    التدقيق شغله يشيل التفاصيل غير المؤكدة، فالنقص شوية حاجة طبيعية. اللي
    ماينفعش: نص ضاع أكتر من الحد، أو مشهد فضل فاضي، أو اللي فضل مش قادر يملأ
    طول الفيديو المطلوب. النسبة بتتظبط من الإعدادات.
    """
    cfg = config.CFG if cfg is None else cfg
    scenes = (data or {}).get("scenes") or []
    after = _words(data)
    if before <= 0:
        return data
    if not scenes or after == 0 or any(not str(s.get("narration") or "").strip() for s in scenes):
        raise PermanentError("التدقيق فشل: مشهد فاضي أو النص اتشال بالكامل")
    shrink = 1.0 - after / float(before)
    limit = _share(cfg, "fact_check_max_shrink", DEFAULT_MAX_SHRINK)
    if not _strict(cfg):
        print("Fact-check: text shrank %.0f%% (%d -> %d words) - tolerated "
              "(fact_check_strict=false)" % (shrink * 100, before, after), flush=True)
        data["fact_check_shrink"] = round(shrink, 4)
        return data
    if shrink > limit:
        raise PermanentError(
            "التدقيق شال %.0f%% من الكلام (%d -> %d كلمة)، والحد %.0f%% - البناء وقف"
            % (shrink * 100, before, after, limit * 100))
    data["fact_check_shrink"] = round(shrink, 4)
    dropped = (data or {}).get("religious_dropped") or []
    if shrink >= 0.02 and dropped:
        # النقص هنا مش من التدقيق: الحارس الشرعي أسقط مشهد، والنص نفسه ما اتغيرش
        print("Fact-check: net -%.0f%% (%d -> %d words) - %d scene(s) dropped by the "
              "religious guard, no scene text changed"
              % (shrink * 100, before, after, len(dropped)), flush=True)
    elif shrink >= 0.02:
        print("Fact-check: text shrank %.0f%% (%d -> %d words), limit %.0f%%"
              % (shrink * 100, before, after, limit * 100), flush=True)
    if (data or {}).get("fact_check_skipped"):
        print("Fact-check: UNCHECKED - %s" % data["fact_check_skipped"], flush=True)
    return data


# ---------- مسار بديل من غير أي موديل ----------

_LOCAL_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ب", "ل", "ف", "ك")
_LOCAL_SUFFIXES = ("هم", "هن", "ها", "كم", "نا", "ات", "ين", "ون", "ان", "ة")
_PUNCT = "«»\"'()[]{}،,.:;!?؟-—–"


def _norm_ar(text):
    """تطبيع للمقارنة: تشكيل، همزات، تاء مربوطة، أرقام عربية، ترقيم."""
    t = str(text or "")
    t = re.sub(r"[\u064B-\u0652\u0670\u0640]", "", t)
    for a, b in (("أ", "ا"), ("إ", "ا"), ("آ", "ا"), ("ٱ", "ا"), ("ة", "ه"),
                 ("ى", "ي"), ("ؤ", "و"), ("ئ", "ي")):
        t = t.replace(a, b)
    for a, b in zip("٠١٢٣٤٥٦٧٨٩", "0123456789"):
        t = t.replace(a, b)
    return t


def _stem(word):
    """جذر تقريبي: نشيل حرف جر/تعريف في الأول وضمير/جمع في الآخر."""
    w = str(word or "").strip(_PUNCT)
    for pre in _LOCAL_PREFIXES:
        if w.startswith(pre) and len(w) - len(pre) >= 3:
            w = w[len(pre):]
            break
    for suf in _LOCAL_SUFFIXES:
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            break
    return w


def _numbers(text):
    return set(re.findall(r"\d{1,4}", _norm_ar(text)))


def _tokens(sentence):
    """الكلمات المعنوية في الجملة (بدون أدوات ولا كلمات مشتركة)."""
    out = set()
    for w in _norm_ar(sentence).split():
        w = w.strip(_PUNCT)
        if len(w) >= 4 and w not in STOP_WORDS:
            out.add(w)
    return out


def local_audit(data, cfg=None, http=requests, log=print):
    """تدقيق من غير موديل: كل رقم واسم في النص لازم يظهر في مرجع ويكيبيديا.

    ده المسار اللي بيشتغل لما كل الموديلات المجانية تخلص كوتتها. بيرجع رد
    بشكل رد المدقق (scenes + claims) لو النص كله متغطي بالمراجع، أو
    (None, why) لو فيه حاجة مش متغطية - وقتها النص يفضل محتاج تدقيق موديل.
    """
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("fact_check_local_audit", True):
        return None, "fact_check_local_audit مقفول"
    if not cfg.get("wiki_check", True):
        return None, "wiki_check مقفول"
    try:
        refs = wiki_context(data.get("topic", ""), http, log)
    except LookupUnavailable as e:
        return None, "مفيش مرجع: %s" % str(e)[:120]
    if not refs:
        return None, "مفيش مرجع مستقل"
    ref = _norm_ar(" ".join(str(r.get("text") or "") for r in refs))
    ref_stems = set(_stem(w) for w in ref.split())
    ref_nums = _numbers(ref)
    claims, bad = [], []
    for i, sc in enumerate(data.get("scenes") or []):
        text = str((sc or {}).get("narration") or "")
        for sent in re.split(r"(?<=[.!؟])\s+", text):
            toks = _tokens(sent)
            nums = _numbers(sent)
            if not nums and len(toks) < 3:
                continue                      # جملة عامة: مفيش ادعاء محدد
            missing_nums = [n for n in nums if n not in ref_nums]
            missing_toks = [t for t in toks if _stem(t) not in ref_stems]
            covered = (not missing_nums
                       and len(missing_toks) <= max(1, len(toks) // 3))
            claims.append({"claim": sent.strip()[:200],
                           "confidence": "high" if covered else "low",
                           "action": "kept" if covered else "softened",
                           "scene": i})
            if not covered:
                bad.append((i + 1, missing_nums or missing_toks[:3]))
    if not claims:
        return None, "مفيش ادعاءات محددة أقدر أطابقها بالمرجع"
    if bad:
        return None, ("%d من %d ادعاء مش في المرجع (مثال: مشهد %s: %s)"
                      % (len(bad), len(claims), bad[0][0],
                         ", ".join(str(x) for x in bad[0][1][:3])))
    return ({"scenes": [{"narration": str((s or {}).get("narration") or "")}
                        for s in data.get("scenes") or []],
             "claims": claims}, "")


def fact_check(data, gemini_fn, cfg=None, http=requests):
    before = _words(data)
    orig = [str(x.get("narration") or "") for x in data.get("scenes") or []]
    stats = {"by_scene": {}, "unattributed": 0}
    data = fact_check_v1(data, gemini_fn, cfg, stats=stats, orig=orig)
    data = fact_check2(data, gemini_fn, cfg, http, stats=stats, orig=orig)
    # قبل الحارس الشرعي، عشان ترقيم المشاهد لسه زي الأصل
    data = keep_edited_only(data, orig, stats, cfg)
    # الحارس قبل فحص النقص: المشاهد اللي بتتشال لازم تتحسب في النقص
    data = religious.check_and_fix(data, gemini_fn, cfg)
    return shrink_guard(data, before, cfg)

# ---- قاعدة المطابقة المعدّلة (حارس الموضوع) ----
# العنوان لازم يحتوي أول كلمة معنى في الموضوع، مش أي كلمة مشتركة:
# موضوع «سر السفينة المجهولة في فتوحات الأندلس» عدّى على مقال «الدولة الأموية
# في الأندلس» لمجرد كلمة «الأندلس»، والتدقيق بعدها بياخد نص مش عن الموضوع على
# إنه دليل - وده بالظبط عيب #97. التعريفات دي بتغلب اللي فوق لأن بايثون بياخد
# آخر تعريف في الملف، والـcall sites بتقرا الاسم وقت التنفيذ.
_GEO_WORDS = {"الأندلس", "الاندلس", "مصر", "مكة", "الطائف", "الشام", "العراق",
              "الحجاز", "القدس", "بغداد", "دمشق", "اليمن", "المدينة", "فلسطين",
              "سوريا", "الأردن", "الاردن", "إيران", "ايران", "تركيا"}


def _content_words(phrase):
    """كلمات الموضوع المعنوية: بدون أدوات ولا أسماء أماكن عامة."""
    out = []
    for w in _phrase_words(phrase):
        bare = _bare(w)
        if bare.lower() in STOP_WORDS or bare in _GEO_WORDS or w in _GEO_WORDS:
            continue
        out.append(bare)
    return out


def _queries(phrase):
    """جملة الموضوع كاملة، وبعدها ذيولها وبداياتها.

    الذيل بيساعد لما الجملة الوصفية تبوّظ البحث، والبداية (أول كلمتين) هي اللي
    بتجيب المقال الحقيقي، لأن أول كلمة في الموضوع هي موضوع الفيديو نفسه.
    """
    words = str(phrase or "").split()
    out, seen = [], set()
    for n in ((len(words), 4, 3, 2) if len(words) > 1 else (1,)):
        if n < 1 or n > len(words):
            continue
        for q in (" ".join(words[-n:]), " ".join(words[:n])):
            q = q.strip()
            if q and q not in seen:
                seen.add(q)
                out.append(q)
    return out


def _title_matches(title, words):
    """العنوان لازم يحتوي أول كلمة معنى في الموضوع، وكلمة معنى تانية لو فيه غيرها."""
    t = _bare(str(title or ""))
    content = []
    for w in words:
        bare = _bare(w)
        if bare.lower() in STOP_WORDS or bare in _GEO_WORDS or w in _GEO_WORDS:
            continue
        content.append(bare)
    if not content:
        return False
    if content[0] not in t:
        return False
    if len(content) == 1:
        return True
    return any(w in t for w in content[1:])
