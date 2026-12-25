"""مراجعة سكربت موجود من غير إعادة توليده.

بياخد ملف job (اللي جوّه state.json تحت مفتاح job) وبيشغّل نفس سلسلة المراجعة
اللي في factcheck.fact_check2: المزوّد الأول (OpenRouter/Gemini)، وبعده
Cloudflare Workers AI، وبعده Groq. اللوج بيقول مين رد، ولو محدش رد بيقولها
صريحة بدل ما يعدّي مرور ساكن على إنه تدقيق.

مابينشرش حاجة ومابيلمسش state.json: بيكتب job بعد المراجعة في ملف، وبيطبع سطر
نتيجة واحد يقدر الـworkflow يقراه:

    REVIEW RESULT: audited=yes provider=cloudflare claims=14 words=339 floor=10 edits=0 scenes=21

audited=no معناها إن مفيش مزوّد رجّع تدقيق حقيقي، والسكربت ده مايتنشرش.
"""
import contextlib
import io
import json
import sys

from autovideo import config
from autovideo.script import factcheck, providers


class _Tee:
    """بيكتب على الشاشة وفي نفس الوقت بيجمع النص، عشان نقرا اللوج بعدين."""

    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for stream in self.streams:
            stream.write(text)

    def flush(self):
        for stream in self.streams:
            stream.flush()


def load_job(path):
    """الـjob من ملف state.json، أو من ملف job مباشرة."""
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    job = data.get("job") if isinstance(data, dict) and "job" in data else data
    if not isinstance(job, dict) or not job.get("scenes"):
        raise SystemExit("no job with scenes in %s" % path)
    return job


def review_call(cfg):
    """نداء المراجعة بنفس دور review اللي البايبلاين بيستخدمه."""

    def call(prompt):
        return providers.text(prompt, cfg=cfg, role="review")

    return call


def answered_by(text):
    """(المزوّد، عدد الادعاءات) من آخر سطر «answered by» في اللوج، أو ("", 0)."""
    provider, claims = "", 0
    for line in str(text or "").splitlines():
        if "answered by " not in line:
            continue
        head = line.split("answered by ", 1)[1]
        if "(" in head and head.rstrip().endswith(")"):
            provider = head[head.rindex("(") + 1:head.rindex(")")].strip()
        try:
            claims = int(line.split("REVIEW:", 1)[1].split("claim", 1)[0].strip())
        except (IndexError, ValueError):
            claims = 0
    return provider, claims


def summarise(before, after, skipped, text, floor):
    """سطر النتيجة الواحد اللي الـworkflow بيقراه."""
    provider, claims = answered_by(text)
    edits = sum(1 for a, b in zip(before, after) if a != b)
    audited = "no" if skipped or not provider else "yes"
    return ("REVIEW RESULT: audited=%s provider=%s claims=%d words=%d floor=%d "
            "edits=%d scenes=%d"
            % (audited, provider or "none", claims,
               sum(len(t.split()) for t in before), floor, edits, len(before)))


def flagged_from_log(text):
    """أسماء المعلومات اللي التدقيق شالها أو لطّفها، من سطور اللوج."""
    out = []
    for line in str(text or "").splitlines():
        s = line.strip()
        # لوج الـCI بيحط طابع وقت في أول السطر؛ بنشيله قبل ما نقرا السطر.
        if s[:1].isdigit() and " - " in s:
            s = "- " + s.split(" - ", 1)[1]
        if not s.startswith("- "):
            continue
        parts = s[2:].split(None, 2)
        if len(parts) == 3 and parts[1] in ("removed", "softened"):
            name = parts[2].strip()
            if name:
                out.append(name)
    return out


def flagged_claims(text, before, after):
    """اللي التدقيق رفضه والنص لسه فيه. المرفوض اللي اتشال مش بيتحسب."""
    return [n for n in flagged_from_log(text) if any(n in t for t in after)]


def guard_line(flags, skipped=""):
    """سطر الحراسة: النشر مرفوض لو مفيش تدقيق أو فيه حاجة مرفوضة لسه في النص."""
    if skipped:
        return ("REVIEW GUARD: no usable audit (%s) - publishing refused"
                % str(skipped)[:100])
    if not flags:
        return "REVIEW GUARD: clear - no removed or softened claim left in the narration"
    return ("REVIEW GUARD: %d flagged claim(s) still in the narration (top: %s) - "
            "publishing refused" % (len(flags), flags[0][:80]))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv:
        raise SystemExit("usage: python -m autovideo.script.review_only "
                         "<state.json> [out.json]")
    src = argv[0]
    out_path = argv[1] if len(argv) > 1 else ""
    cfg = config.CFG
    job = load_job(src)
    before = [str(s.get("narration") or "") for s in job["scenes"]]
    print("SCRIPT: %s" % job.get("title", ""), flush=True)
    print("SCRIPT: %d scenes, %d words"
          % (len(before), sum(len(t.split()) for t in before)), flush=True)
    data = {"topic": job.get("topic", ""), "title": job.get("title", ""),
            "description": job.get("description", ""),
            "scenes": [{"narration": t} for t in before]}
    buf = io.StringIO()
    skipped = ""
    try:
        with contextlib.redirect_stdout(_Tee(sys.stdout, buf)):
            data = factcheck.fact_check2(data, review_call(cfg), cfg)
        skipped = str(data.get("fact_check_skipped") or "")
    except Exception as e:                     # مفيش تدقيق، وبنقول السبب
        skipped = "%s: %s" % (type(e).__name__, str(e)[:160])
        print("REVIEW: the review call failed (%s)" % skipped, flush=True)
    after = [str(s.get("narration") or "") for s in data.get("scenes") or []]
    if len(after) != len(before):
        after = before                          # رد مش على الشكل: مفيش تعديل
    floor = factcheck._claims_floor(cfg, sum(len(t.split()) for t in before))
    line = summarise(before, after, skipped, buf.getvalue(), floor)
    print(line, flush=True)
    flags = flagged_claims(buf.getvalue(), before, after)
    print(guard_line(flags, skipped), flush=True)
    if out_path:
        job = dict(job)
        job["scenes"] = [dict(s, narration=t) for s, t in zip(job["scenes"], after)]
        if skipped:
            job["fact_check_skipped"] = skipped
        else:
            job.pop("fact_check_skipped", None)
        job["review_result"] = line
        job["review_clear"] = bool(not skipped and not flags)
        job["review_flagged_unchanged"] = len(flags)
        job["review_top_flag"] = (flags[0][:120] if flags else "")
        with open(out_path, "w", encoding="utf-8") as fh:
            json.dump(job, fh, ensure_ascii=False, indent=1)
        print("SCRIPT: audited copy written to %s" % out_path, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
