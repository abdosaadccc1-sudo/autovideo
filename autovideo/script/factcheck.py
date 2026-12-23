"""مراجعة الحقائق: تدقيق مباشر، ثم مقارنة بمراجع ويكيبيديا.

المراجعة بتحافظ على عدد المشاهد وطولها، وبترفض أي رد مش على الشكل، وبترجع
النص زي ما هو لو حصل خطأ. أي معلومة مش متأكد منها بتتلطّف أو بتتشال.
"""
import json
import re

import requests

from autovideo import config
from autovideo.errors import PermanentError, QuotaStop
from autovideo.script import religious


def _strict(cfg):
    """الفشل بيوقف البناء افتراضيًا: سكربت من غير تدقيق مايتنشرش."""
    return bool(cfg.get("fact_check_strict", True))


def _fail(cfg, what, err, log=print):
    msg = "التدقيق فشل (%s): %s" % (what, str(err)[:200])
    if _strict(cfg):
        raise PermanentError(msg + " - البناء وقف بدل ما ينشر سكربت من غير مراجعة")
    log(msg + " - بنكمل (fact_check_strict=false)")

UA = {"User-Agent": "autovideo/1.0 (personal documentary project)"}


def wiki_context(topic, http=requests):
    """أول 3 مقالات ويكيبيديا (عربي وإنجليزي) عن الموضوع، أو قايمة فاضية."""
    m = re.search(r"\(([^)]+)\)", str(topic))
    en = m.group(1).strip() if m else ""
    ar = re.sub(r"\([^)]*\)", " ", str(topic)).strip()
    out = []
    for lang, q in (("ar", ar), ("en", en or ar)):
        if not q:
            continue
        try:
            r = http.get("https://%s.wikipedia.org/w/api.php" % lang, params={
                "action": "query", "format": "json", "generator": "search",
                "gsrsearch": q, "gsrlimit": 2,
                "prop": "extracts|info", "exintro": 1, "explaintext": 1,
                "exchars": 1500, "inprop": "url", "redirects": 1},
                headers=UA, timeout=30)
            r.raise_for_status()
            pages = sorted((r.json().get("query") or {}).get("pages", {}).values(),
                           key=lambda x: x.get("index", 99))
            for pg in pages:
                txt = (pg.get("extract") or "").strip()
                if len(txt) > 200:
                    out.append({"title": pg.get("title", ""),
                                "url": pg.get("fullurl", ""), "text": txt})
        except Exception as e:
            print("Wikipedia lookup skipped (%s): %s" % (lang, type(e).__name__))
    return out[:3]


def fact_check_v1(data, gemini_fn, cfg=None):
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
        res = gemini_fn(
            "أنت مدقق حقائق صارم لفيديوهات معلومات وثائقية. راجع النص التالي: "
            "صحّح أي معلومة خاطئة، وأي رقم أو تاريخ أو اسم غير مؤكد احذفه أو صغه بشكل عام "
            "(مثل: قبل آلاف السنين، نحو، يقدّر العلماء)، ولا تخترع معلومات جديدة. "
            "حافظ على نفس الأسلوب وعدد المشاهد وطول كل مشهد تقريبا، وعلى السؤال في أول مشهد "
            "والسؤال والجملة الختامية في آخر مشهد. "
            "أعد JSON فقط بهذا الشكل: "
            '{"title": "...", "description": "...", "scenes": [{"narration": "..."}], '
            '"changes": ["وصف مختصر لكل تعديل"]}\n\n' + inp)
        sc = res.get("scenes", [])
        if len(sc) != len(data["scenes"]) or not all(x.get("narration") for x in sc):
            _fail(cfg, "bad response shape", "عدد المشاهد أو النصوص ناقصة")
            return data
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if res.get("title"):
            data["title"] = res["title"]
        if res.get("description"):
            data["description"] = res["description"]
        ch = res.get("changes", [])
        print("Fact-check: %d change(s)" % len(ch))
        for c in ch[:8]:
            print(" -", str(c)[:120])
    except (QuotaStop, PermanentError):
        raise
    except Exception as e:
        _fail(cfg, "fact_check_v1", e)
    return data


def fact_check2(data, gemini_fn, cfg=None, http=requests):
    """مراجعة متشككة مقابل ويكيبيديا، مع تسجيل المراجع في data["sources"]."""
    cfg = config.CFG if cfg is None else cfg
    if not cfg.get("fact_check2", True):
        return data
    try:
        orig = [x["narration"] for x in data["scenes"]]
        inp = json.dumps({"scenes": [{"narration": t} for t in orig]}, ensure_ascii=False)
        refs = wiki_context(data.get("topic", ""), http) if cfg.get("wiki_check", True) else []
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
        res = gemini_fn(
            "أنت مراجع حقائق متشكك لفيديو وثائقي. " + ref_txt +
            "1) استخرج أخطر المعلومات المحددة في النص (أرقام، تواريخ، أسماء، "
            "أسباب مؤكدة، مقارنات، أرقام قياسية). "
            "2) قيّم ثقتك في كل معلومة: high أو medium أو low. "
            "3) أعد كتابة كل مشهد بحيث تبقى معلومات high كما هي، وتُصاغ medium "
            "بصيغة تقريبية أو تحفظية (يُعتقد، نحو، حسب روايات)، وتُحذف معلومات low "
            "أو تُعمّم، دون اختراع أي معلومة جديدة. "
            "حافظ على نفس عدد المشاهد وطول كل مشهد تقريبا والأسلوب "
            "والسؤال في أول مشهد والجملة الختامية في آخر مشهد. "
            'أعد JSON فقط بهذا الشكل: {"scenes": [{"narration": "..."}], '
            '"claims": [{"claim": "...", "confidence": "high|medium|low", '
            '"action": "kept|softened|removed"}]}\n\n' + inp)
        sc = res.get("scenes", [])
        if len(sc) != len(orig) or not all(x.get("narration") for x in sc):
            _fail(cfg, "fact_check2 bad response shape", "عدد المشاهد أو النصوص ناقصة")
            return data
        if not all(len(n["narration"]) >= 0.6 * len(o) for o, n in zip(orig, sc)):
            _fail(cfg, "fact_check2", "النص اتقلص أكتر من المسموح")
            return data
        for old, new in zip(data["scenes"], sc):
            old["narration"] = new["narration"]
        if refs:
            data["sources"] = [{"title": r["title"], "url": r["url"]}
                               for r in refs if r["url"]]
        cl = res.get("claims", [])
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


def fact_check(data, gemini_fn, cfg=None, http=requests):
    data = fact_check_v1(data, gemini_fn, cfg)
    data = fact_check2(data, gemini_fn, cfg, http)
    # حارس الدقة الشرعية آخر خطوة، عشان يشوف النص بعد أي تعديل تاني.
    return religious.check_and_fix(data, gemini_fn, cfg)
