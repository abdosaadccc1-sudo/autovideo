"""فحص الموديلات المجانية على OpenRouter: نداء قصير واحد لكل موديل.

ليه: اللوج أثبت إن موديل مجاني ممكن يرد 429 على كل نداء، مهما كانت جودته في
العربي. الفحص ده بيقول مين بيرد دلوقتي فعلاً، بمفتاح البايبلاين نفسه، من غير
ما يبني حاجة ومن غير ما يلمس work/ ولا state.json.

مابيطبعش أي قيمة سرية: الاسم والموديل والحالة والزمن وأول حروف من الرد بس.
"""
import sys
import time

import requests

from autovideo.script import providers

# أسماء الموديلات زي ما بتتكتب في الإعدادات بالظبط
MODELS = (
    "google/gemma-4-31b-it:free",
    "google/gemma-4-26b-a4b-it:free",
    "z-ai/glm-5.3:free",
    "nvidia/nemotron-3.5-super-vl:free",
    "nvidia/nemotron-3-ultra-550b-a55b:free",
    "nvidia/nemotron-3.5-lightning:free",
    "prime-intellect/intellect-4:free",
)

PROMPT = "اكتب جملة واحدة قصيرة بالعربية الفصحى عن البحر."
MAX_TOKENS = 40
BUDGET = 45.0        # سقف النداء الواحد في الفحص: مش نداء بايبلاين، فميزانية أوسع


def probe(model, key, http=requests, log=print):
    """(حالة، زمن، ملاحظة) لموديل واحد: نداء واحد قصير."""
    body = {"model": model, "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": PROMPT}]}
    headers = {"Authorization": "Bearer " + key, "X-Title": "autovideo"}
    t0 = time.monotonic()
    try:
        r = http.post(providers.OPENROUTER_URL, headers=headers, json=body,
                      timeout=BUDGET)
    except Exception as e:
        elapsed = time.monotonic() - t0
        log("PROBE %s: no answer after %.1fs (%s)"
            % (model, elapsed, type(e).__name__), flush=True)
        return ("no-answer", elapsed, type(e).__name__)
    elapsed = time.monotonic() - t0
    status = getattr(r, "status_code", None)
    text = str(getattr(r, "text", "") or "")
    retry_after = ""
    headers_out = getattr(r, "headers", None) or {}
    if headers_out.get("Retry-After"):
        retry_after = ", Retry-After %ss" % headers_out.get("Retry-After")
    if status == 200:
        try:
            payload = r.json()
            content = ((payload.get("choices") or [{}])[0]
                       .get("message") or {}).get("content") or ""
        except Exception:
            content = ""
        note = " ".join(str(content).split())[:80]
        log("PROBE %s: answered in %.1fs (HTTP 200, %d chars): %s"
            % (model, elapsed, len(content), note or "(empty)"), flush=True)
        return ("answered", elapsed, note)
    if status == 429:
        log("PROBE %s: HTTP 429 out of quota in %.1fs%s"
            % (model, elapsed, retry_after), flush=True)
        return ("429", elapsed, "out of quota" + retry_after)
    if status == 404:
        log("PROBE %s: HTTP 404 not available in %.1fs" % (model, elapsed),
            flush=True)
        return ("404", elapsed, "not available")
    log("PROBE %s: HTTP %s in %.1fs: %s"
        % (model, status, elapsed, " ".join(text.split())[:120]), flush=True)
    return ("http-%s" % status, elapsed, " ".join(text.split())[:120])


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    models = tuple(argv) if argv else MODELS
    key = providers.openrouter_key()
    if not key:
        print("PROBE: no OpenRouter key in config.json or the environment",
              flush=True)
        return 2
    providers.log_budget(log=print, where="before probe")
    results = {}
    for model in models:
        status, elapsed, note = probe(model, key)
        results[model] = status
    providers.log_budget(log=print, where="after probe")
    answered = [m for m in models if results.get(m) == "answered"]
    print("PROBE DONE: %d of %d answered - %s"
          % (len(answered), len(models), ", ".join(answered) or "none"),
          flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
